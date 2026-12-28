import json

from review_scout import consent
from review_scout.findings.claims import apply_claims, parse_claims
from review_scout.findings.grouping import group_leads
from review_scout.model_context import prepare_request, unsafe
from scout_core.model_types import OpenAIChatMessage, OpenAIChatRequest


def checked_transport(request, timeout):
    data = consent.direct(request, timeout)
    (choice,) = json.loads(data)["choices"]
    message = choice["message"]
    if (
        message.keys() - {"role", "content", "tool_calls"}
        or message.get("tool_calls")
        or choice.get("finish_reason", "stop") != "stop"
    ):
        raise ValueError
    return data


def metadata(args):
    return dict(
        profile=(args.profile or ["reasoning"])[0],
        model=None,
        locality="unknown",
        status="incomplete",
        omitted=[],
        lead_ids=[],
        failure="no_evidence",
    )


def run_model(report, plan, selection, spec, args):
    info = metadata(args)
    report = report | dict(investigation=info)
    pack = prepare_request(plan, selection.changes if selection else None, spec)
    if not pack:
        return report | dict(
            status="incomplete",
            coverage=report["coverage"] | dict(required="incomplete"),
        )
    info.update(omitted=pack["omissions"], failure="unavailable")
    try:
        selected = consent.select(
            llm=args.llm, profiles=args.profile, allow_remote=args.allow_remote
        )
        from dataclasses import replace

        target = replace(
            selected.target,
            timeout_seconds=min(selected.target.timeout_seconds,
                                getattr(args, "timeout_seconds", 3600)),
        )
        import re

        if not re.fullmatch(r"[a-zA-Z0-9._:/-]+", target.model) or unsafe(target.model):
            raise ValueError
        info.update(
            model=target.model,
            locality="local" if consent._is_local_url(target.base_url) else "remote",
            failure="invalid_response",
        )
        system = pack["system"].replace(
            "{claims:", '{"schema":"review-claims/1","scope":"copy scope_id","claims":'
        )
        request = OpenAIChatRequest(
            target.model,
            (
                OpenAIChatMessage("system", system),
                OpenAIChatMessage("user", pack["user"]),
            ),
            min(target.max_tokens, 4096),
            dict(
                {
                    k: v
                    for k, v in target.parameters.items()
                    if k in ("temperature", "top_p", "seed")
                },
                stream=False,
                response_format={"type": "json_object"},
            ),
        )
        response = consent.complete_chat(
            target, request, api_key=selected.api_key, transport=checked_transport
        )
        if response.choices[0].message.role != "assistant" or unsafe(response.content):
            raise ValueError
        claims = parse_claims(json.loads(response.content), report["scope"]["id"])
        refs = {}
        for item in json.loads(pack["user"])["evidence"]:
            if "gate" in item:
                refs[item["id"]] = {"id": item["id"]}
            elif "quote" in item:
                refs[item["id"]] = {
                    k: item[k]
                    for k in ("id", "repo", "path", "side", "start", "end", "quote")
                }
        for claim in claims:
            claim["refs"] = [refs[key] for key in claim["refs"]]
        result = apply_claims(report, claims, selection)
        if result["rejected"]:
            raise ValueError
        info.update(
            status="complete", failure=None, lead_ids=sorted(c["id"] for c in claims)
        )
        if not claims:
            return report
        proposals = []
        for source, review in (("external", report), ("model", result)):
            for lead in review["findings"]:
                proposals.extend(
                    dict(p, source=source) for p in lead.get("proposals", [lead])
                )
        return report | dict(findings=group_leads(report, proposals))
    except TimeoutError:
        info["failure"] = "timeout"
    except Exception:
        pass
    if info["failure"]:
        return report | dict(
            status="incomplete",
            coverage=report["coverage"] | {"required": "incomplete"},
            limitations=[
                *report["limitations"],
                "Investigation unavailable or invalid response",
            ],
        )
