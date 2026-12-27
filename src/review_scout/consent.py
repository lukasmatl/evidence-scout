import re
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from scout_core.config import _is_local_url, profile_target, resolve_model_target
from scout_core.transport import complete_chat


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def direct(request, timeout):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=timeout) as response:
        return response.read()


def select(*, llm=0, profiles=(), allow_remote=0, environment=None):
    if llm not in (0, 1) or allow_remote not in (0, 1) or len(profiles) > 1:
        raise ValueError("Repeated investigation option")
    if not profiles and not llm:
        return None
    name = profiles[0] if profiles else "reasoning"
    if not name.strip():
        raise ValueError("Blank profile")
    role, target = profile_target(name, environment)
    url = target.base_url
    parts = urlsplit(url)
    if not re.fullmatch(
        r"https?://(?:[a-zA-Z0-9._-]+|\[[a-fA-F0-9:]+\])(?::[0-9]+)?(?:/[!-~]*)?", url
    ) or any(c in url for c in "?#\\"):
        raise ValueError("Invalid endpoint")
    if not _is_local_url(url) and (not allow_remote or parts.scheme != "https"):
        raise ValueError("Remote investigation requires HTTPS and --allow-remote")
    return resolve_model_target(target, name=role, environment=environment)


def investigate(request, **options):
    selected = select(**options)
    if selected is not None:
        return complete_chat(
            selected.target, request, api_key=selected.api_key, transport=direct
        )
    return None
