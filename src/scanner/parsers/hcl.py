"""HCL / OpenTofu / Terraform parser returning providers, resources, modules, lines, and snippets."""

import re
from dataclasses import dataclass
from pathlib import Path

from scanner.parsers.base import ParsedItem, extract_snippet

_BLOCK_START_RE = re.compile(
    r"^\s*(terraform|required_providers|provider|resource|data|module)\b([^\{]*)\{\s*(?:#.*|//.*)?$"
)
_LABELS_RE = re.compile(r'"([^"]+)"')
_KV_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(.+?)\s*(?:#.*|//.*)?$")
_INLINE_PROVIDER_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*\{")


@dataclass(frozen=True)
class HclProviderUsage(ParsedItem):
    """One entry inside ``terraform { required_providers { ... } }``."""

    local_name: str
    source: str
    version: str | None = None


@dataclass(frozen=True)
class HclResourceUsage(ParsedItem):
    """One ``resource`` or ``data`` block in HCL."""

    block_kind: str  # "resource" or "data"
    resource_type: str
    resource_name: str
    attributes: dict[str, tuple[str, int]]


@dataclass(frozen=True)
class HclModuleUsage(ParsedItem):
    """One ``module`` block in HCL."""

    module_name: str
    source: str
    version: str | None = None


@dataclass(frozen=True)
class HclParseResult:
    """Structured usages extracted from an HCL file."""

    providers: list[HclProviderUsage]
    resources: list[HclResourceUsage]
    modules: list[HclModuleUsage]


def _strip_quotes(raw: str) -> str:
    val = raw.strip().rstrip(",")
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        return val[1:-1]
    return val


def _find_matching_brace(lines: list[str], start_idx: int) -> int:
    """Return 0-based line index of the closing ``}`` matching the ``{`` on ``start_idx``."""
    depth = 0
    in_block_comment = False
    for idx in range(start_idx, len(lines)):
        line = lines[idx]
        i = 0
        in_string = False
        while i < len(line):
            ch = line[i]
            nxt = line[i + 1] if i + 1 < len(line) else ""
            if in_block_comment:
                if ch == "*" and nxt == "/":
                    in_block_comment = False
                    i += 2
                    continue
                i += 1
                continue
            if not in_string:
                if ch == "#" or (ch == "/" and nxt == "/"):
                    break
                if ch == "/" and nxt == "*":
                    in_block_comment = True
                    i += 2
                    continue
            if ch == '"' and (i == 0 or line[i - 1] != "\\"):
                in_string = not in_string
            elif not in_string:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        return idx
            i += 1
    return len(lines) - 1


def _parse_required_providers(
    lines: list[str],
    block_start_idx: int,
    block_end_idx: int,
    file_path: str,
) -> list[HclProviderUsage]:
    providers: list[HclProviderUsage] = []
    idx = block_start_idx + 1
    while idx < block_end_idx:
        match = _INLINE_PROVIDER_RE.match(lines[idx])
        if not match:
            idx += 1
            continue
        local_name = match.group(1)
        entry_end = _find_matching_brace(lines, idx)
        source: str | None = None
        version: str | None = None
        for inner_idx in range(idx + 1, min(entry_end, block_end_idx)):
            kv = _KV_RE.match(lines[inner_idx])
            if not kv:
                continue
            key, val = kv.group(1), _strip_quotes(kv.group(2))
            if key == "source":
                source = val
            elif key == "version":
                version = val
        if source:
            providers.append(
                HclProviderUsage(
                    file_path=file_path,
                    line_start=idx + 1,
                    line_end=entry_end + 1,
                    snippet=extract_snippet(lines, idx + 1, entry_end + 1),
                    local_name=local_name,
                    source=source,
                    version=version,
                )
            )
        idx = entry_end + 1
    return providers


def parse_hcl(content: str, file_path: str) -> HclParseResult:
    """Parse ``.tf`` HCL text into providers, resources, and modules with locations."""
    lines = content.splitlines()
    providers: list[HclProviderUsage] = []
    resources: list[HclResourceUsage] = []
    modules: list[HclModuleUsage] = []

    idx = 0
    while idx < len(lines):
        match = _BLOCK_START_RE.match(lines[idx])
        if not match:
            idx += 1
            continue

        block_kind = match.group(1)
        labels = _LABELS_RE.findall(match.group(2))
        block_end = _find_matching_brace(lines, idx)

        if block_kind == "terraform":
            # Scan inside terraform {} for required_providers {}
            sub = idx + 1
            while sub < block_end:
                sub_match = _BLOCK_START_RE.match(lines[sub])
                if sub_match and sub_match.group(1) == "required_providers":
                    rp_end = _find_matching_brace(lines, sub)
                    providers.extend(_parse_required_providers(lines, sub, rp_end, file_path))
                    sub = rp_end + 1
                else:
                    sub += 1
        elif block_kind == "required_providers":
            providers.extend(_parse_required_providers(lines, idx, block_end, file_path))
        elif block_kind in ("resource", "data") and len(labels) >= 2:
            attrs: dict[str, tuple[str, int]] = {}
            sub = idx + 1
            while sub < block_end:
                # Skip nested sub-blocks for top-level attribute map
                if "{" in lines[sub] and not _KV_RE.match(lines[sub]):
                    sub = _find_matching_brace(lines, sub) + 1
                    continue
                kv = _KV_RE.match(lines[sub])
                if kv:
                    attrs[kv.group(1)] = (_strip_quotes(kv.group(2)), sub + 1)
                sub += 1
            resources.append(
                HclResourceUsage(
                    file_path=file_path,
                    line_start=idx + 1,
                    line_end=block_end + 1,
                    snippet=extract_snippet(lines, idx + 1, block_end + 1),
                    block_kind=block_kind,
                    resource_type=labels[0],
                    resource_name=labels[1],
                    attributes=attrs,
                )
            )
        elif block_kind == "module" and len(labels) >= 1:
            source = ""
            version: str | None = None
            for sub in range(idx + 1, block_end):
                kv = _KV_RE.match(lines[sub])
                if not kv:
                    continue
                key, val = kv.group(1), _strip_quotes(kv.group(2))
                if key == "source":
                    source = val
                elif key == "version":
                    version = val
            modules.append(
                HclModuleUsage(
                    file_path=file_path,
                    line_start=idx + 1,
                    line_end=block_end + 1,
                    snippet=extract_snippet(lines, idx + 1, block_end + 1),
                    module_name=labels[0],
                    source=source,
                    version=version,
                )
            )

        idx = block_end + 1

    return HclParseResult(providers=providers, resources=resources, modules=modules)


def parse_hcl_file(path: Path, *, root: Path | None = None) -> HclParseResult:
    """Read a ``.tf`` file from disk and parse HCL usages."""
    rel = str(path.relative_to(root)) if root else str(path)
    return parse_hcl(path.read_text(encoding="utf-8"), rel.replace("\\", "/"))
