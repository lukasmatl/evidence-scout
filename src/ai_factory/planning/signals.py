"""Static capability evidence and owner declarations for assessment."""

from collections import defaultdict

REVIEW_SCRIPTS = {
    "test:ui": "test-ui",
    "test:a11y": "test-a11y",
    "bench:render": "bench-render",
    "check:seo": "check-seo",
    "test:numeric-properties": "test-numeric-properties",
}

CAPABILITIES = {
    "package-manifest": "observed",
    "dependency-lock": "configured",
    "runtime-config": "configured",
    "typescript-config": "configured",
    "dotnet-sdk-config": "configured",
    "dotnet-project": "observed",
    "instructions": "observed",
    "script-source": "observed",
    "ci-definition": "configured",
    "api-assertion": "observed",
    "browser-assertion": "observed",
    **{
        f"{name}-script-declared": "declared"
        for name in ("typecheck", "lint", "test", "start", "dev")
    },
}

INTENT_FIELDS = {
    "objectives": list,
    "stage": str,
    "agents": list,
    "preferences.installationScope": str,
    "preferences.reuseGlobalSkills": bool,
    "preferences.preferExistingTools": bool,
    "preferences.minimalSelection": bool,
    "preferences.allowExternalSkills": bool,
    "preferences.maxRecommendedSkills": int,
    "constraints.offlineFirst": bool,
    "constraints.paidExecution": bool,
    "constraints.automaticInstallation": bool,
}


def normalize(repository, findings, intent=None):
    grouped = defaultdict(list)
    for item in findings:
        grouped[item["code"]].append(item)

    signals = []
    # Emit optional review declarations only when observed in the manifest.
    reviews = {
        f"{name}-script-declared": "declared"
        for name in REVIEW_SCRIPTS.values()
        if f"{name}-script-declared" in grouped
    }
    for code, kind in sorted((CAPABILITIES | reviews).items()):
        matches = grouped[code]
        state = "present" if matches else "unknown"
        if not matches and code.endswith("-script-declared"):
            matches = grouped[code.removesuffix("declared") + "empty"]
            if matches:
                state = "absent"
        evidence = [
            dict(
                path=item["sourcePath"],
                selector=item["code"],
                observation=item["unknowns"][0],
                **{key: item[key] for key in ("line", "sha256") if key in item},
            )
            for item in matches
        ]
        confidence = "unknown"
        if matches:
            confidence = (
                "high" if any(i["confidence"] == "high" for i in matches) else "medium"
            )
        signals.append(
            dict(
                id=code,
                repository=repository,
                state=state,
                confidence=confidence,
                evidence=evidence,
                verification="static",
                basis=kind if matches else "unknown",
            )
        )

    if (
        isinstance(intent, dict)
        and type(intent.get("version")) is int
        and intent["version"] == 1
    ):
        for selector, expected in INTENT_FIELDS.items():
            value = intent
            for key in selector.split("."):
                value = value.get(key) if isinstance(value, dict) else None
            if type(value) is not expected:
                continue
            if expected is list and not all(isinstance(item, str) for item in value):
                continue
            signals.append(
                dict(
                    id=f"owner.{selector}",
                    repository=repository,
                    state="absent" if value is False else "present",
                    value=value,
                    confidence="high",
                    verification="static",
                    basis="declared",
                    evidence=[
                        dict(
                            path=".evidence-scout/factory/intent.json",
                            selector=selector,
                            observation="Owner declaration",
                        )
                    ],
                )
            )
    return signals
