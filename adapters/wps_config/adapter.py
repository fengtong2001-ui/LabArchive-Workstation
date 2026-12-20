"""WPS config & difference adapter (MOD-B, pure stdlib, no storage layer).

The adapter owns only WPS configuration/preferences (active toolbars, shortcut
overrides, font fallback table, capability declarations) and routes commands to
injected editor sessions through their public methods or to an injected SHELL-01
shell.  It never imports editors/shell/core/adapters, never reads or writes files,
and never copies document data.  Sessions remain the sole owners of document state.
"""
from __future__ import annotations

import copy

from .catalog import (CAPABILITIES, COMMANDS, COMPONENTS, FONT_FALLBACKS,
                      SCHEMA_VERSION, SHELL_DEFAULT_SHORTCUTS, TOOLBAR_PROFILES,
                      UNVERIFIED_EXTERNAL, VALIDATION, shortcut_map)
from .envelope import CONTRACT_VERSION, error_response, ok

MODULE_ALIASES = ("mod-f", "mod-a", "mod-g")
UNSUPPORTED_STATUSES = ("unsupported", "unverified_external")
MODIFIER_ORDER = ("Mod", "Ctrl", "Alt", "Shift")


def _normalize_combo(combo):
    if not isinstance(combo, str) or not combo.strip():
        raise ValueError("shortcut must be a non-empty string")
    parts = [p.strip() for p in combo.split("+") if p.strip()]
    if not parts:
        raise ValueError("shortcut must include a key")
    mods = []
    key = parts[-1]
    for raw in parts[:-1]:
        low = raw.lower()
        if low in ("mod", "cmd", "command", "meta"):
            canon = "Mod"
        elif low == "ctrl" or low == "control":
            canon = "Ctrl"
        elif low in ("alt", "option", "opt"):
            canon = "Alt"
        elif low == "shift":
            canon = "Shift"
        else:
            raise ValueError("unknown modifier %r" % (raw,))
        if canon not in mods:
            mods.append(canon)
    mods.sort(key=lambda m: MODIFIER_ORDER.index(m))
    if len(key) == 1 or any(ch.isalpha() for ch in key):
        key = key.upper() if len(key) == 1 else key[0].upper() + key[1:]
    return "+".join(mods + [key])


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _col_to_index(letters):
    n = 0
    for ch in letters.upper():
        if not ("A" <= ch <= "Z"):
            raise ValueError("invalid column %r" % letters)
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


def _index_to_col(index):
    if index < 1:
        raise ValueError("column index out of range")
    out = []
    n = index
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out.append(chr(ord("A") + rem))
    return "".join(reversed(out))


def _parse_cell(addr):
    if not isinstance(addr, str):
        raise ValueError("cell reference must be a string")
    text = addr.strip().replace("$", "")
    i = 0
    while i < len(text) and text[i].isalpha():
        i += 1
    if i == 0 or i >= len(text) or not text[i:].isdigit():
        raise ValueError("malformed cell reference %r" % addr)
    row = int(text[i:])
    col = _col_to_index(text[:i])
    if row < 1:
        raise ValueError("row out of range")
    return col, row


def _parse_bounds(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty range")
    parts = text.strip().split(":")
    if len(parts) > 2:
        raise ValueError("malformed range %r" % text)
    c0, r0 = _parse_cell(parts[0])
    c1, r1 = _parse_cell(parts[1] if len(parts) == 2 else parts[0])
    return min(r0, r1), min(c0, c1), max(r0, r1), max(c0, c1)


def _bounds_to_a1(r0, c0, r1, c1):
    a = "%s%d" % (_index_to_col(c0), r0)
    b = "%s%d" % (_index_to_col(c1), r1)
    return a if a == b else a + ":" + b


class WpsConfigAdapter:
    """Headless WPS compatibility configuration and command router."""

    def __init__(self, sessions=None, shell=None):
        self.sessions = {}
        self.shell = shell
        self.active_component = "word"
        self.active_toolbar = {c: COMPONENTS[c]["defaultProfile"] for c in COMPONENTS}
        self.shortcut_overrides = {c: {} for c in COMPONENTS}
        self.events = []
        self.event_seq = 0
        self.trace_seq = 0
        if sessions:
            for comp, session in sessions.items():
                self.attach_session(comp, session)

    # ---------------- envelopes / configuration state ----------------
    def _trace(self):
        self.trace_seq += 1
        return "wps-%04d" % self.trace_seq

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    def _emit(self, event_type, **fields):
        self.event_seq += 1
        ev = {"seq": self.event_seq, "type": event_type}
        ev.update(fields)
        self.events.append(ev)
        return ev

    def attach_session(self, component, session):
        if component not in COMPONENTS:
            return self._err("invalid_request", "unknown component %r" % (component,),
                             reason="unknown_component",
                             details={"component": component,
                                      "supported": list(COMPONENTS)})
        if session is None:
            return self._err("invalid_request", "session must not be None",
                             reason="invalid_session")
        self.sessions[component] = session
        self._emit("session.attached", component=component,
                   sessionId=getattr(session, "session_id", None))
        return ok(component=component, attached=True,
                  sessionId=getattr(session, "session_id", None))

    def attach_shell(self, shell):
        self.shell = shell
        self._emit("shell.attached", hasShell=shell is not None)
        return ok(hasShell=shell is not None)

    def activate_component(self, component):
        if component not in COMPONENTS:
            return self._err("invalid_request", "unknown component %r" % (component,),
                             reason="unknown_component",
                             details={"component": component})
        self.active_component = component
        self._emit("component.activated", component=component,
                   toolbar=self.active_toolbar[component])
        return ok(activeComponent=component, toolbar=self.toolbar_state(component))

    def sync_active_component(self):
        """Sync WPS active component with the focused SHELL-01 pane kind (public port)."""
        if self.shell is None:
            return self.active_component
        try:
            pane = self.shell.focused_pane()
        except Exception:
            pane = None
        kind = getattr(pane, "kind", None) if pane is not None else None
        if kind in COMPONENTS:
            self.active_component = kind
        return self.active_component

    def active_component_info(self):
        self.sync_active_component()
        comp = self.active_component
        return {"component": comp, "label": COMPONENTS[comp]["label"],
                "wpsLabel": COMPONENTS[comp]["wpsLabel"],
                "editorModule": COMPONENTS[comp]["editorModule"],
                "toolbar": self.toolbar_state(comp)}

    def components(self):
        return copy.deepcopy(COMPONENTS)

    def toolbar_state(self, component=None):
        if component is None:
            self.sync_active_component()
        comp = component or self.active_component
        if comp not in COMPONENTS:
            return None
        pid = self.active_toolbar[comp]
        profile = TOOLBAR_PROFILES[comp][pid]
        groups = []
        for group in profile.get("groups") or []:
            cmds = []
            for cid in group.get("commands") or []:
                desc = COMMANDS[cid]
                cmds.append({"id": cid, "label": desc["label"], "route": desc["route"],
                             "status": desc["status"], "capability": desc["capability"],
                             "shortcuts": copy.deepcopy(desc.get("shortcuts") or [])})
            groups.append({"id": group["id"], "label": group["label"], "commands": cmds})
        return {"component": comp, "label": COMPONENTS[comp]["label"],
                "tabLabel": COMPONENTS[comp]["tabLabel"],
                "profile": pid, "profileLabel": profile["label"],
                "profiles": list(COMPONENTS[comp]["profiles"]),
                "groups": groups,
                "stateOnly": True}

    def switch_toolbar(self, component, profile):
        if component not in COMPONENTS:
            return self._err("invalid_request", "unknown component %r" % (component,),
                             reason="unknown_component",
                             details={"component": component})
        if profile not in TOOLBAR_PROFILES[component]:
            return self._err("not_found", "toolbar profile %r not found" % (profile,),
                             reason="profile_not_found",
                             details={"component": component, "profile": profile,
                                      "supported": list(TOOLBAR_PROFILES[component])})
        previous = self.active_toolbar[component]
        self.active_toolbar[component] = profile
        self._emit("toolbar.switched", component=component, previousProfile=previous,
                   profile=profile)
        return ok(component=component, previousProfile=previous, profile=profile,
                  profileLabel=TOOLBAR_PROFILES[component][profile]["label"],
                  noChange=previous == profile, stateOnly=True,
                  sessionStateTouched=False,
                  toolbar=self.toolbar_state(component))

    # ---------------- shortcuts (configuration only) ----------------
    def shortcuts(self, component=None, normalize=True):
        if component is not None:
            if component not in COMPONENTS:
                return None
            overrides = self.shortcut_overrides.get(component) or {}
            raw = shortcut_map(component, overrides=overrides)
            if not normalize:
                return raw
            return {_normalize_combo(k): v for k, v in raw.items()}
        return {comp: self.shortcuts(comp, normalize=normalize) for comp in COMPONENTS}

    def customize_shortcut(self, component, command_id, combo):
        if component not in COMPONENTS:
            return self._err("invalid_request", "unknown component %r" % (component,),
                             reason="unknown_component")
        desc = COMMANDS.get(command_id)
        if desc is None or desc["component"] not in (component, "common"):
            return self._err("not_found", "command %r not available for %s" % (command_id, component),
                             reason="command_not_found",
                             details={"component": component, "command": command_id})
        try:
            normalized = _normalize_combo(combo)
        except ValueError as exc:
            return self._err("validation_failed", str(exc), reason="invalid_shortcut")
        current = self.shortcuts(component, normalize=True) or {}
        existing = current.get(normalized)
        if existing is not None and existing != command_id:
            return self._err("validation_failed",
                             "shortcut %s already bound to %s" % (normalized, existing),
                             reason="shortcut_conflict",
                             details={"component": component, "combo": normalized,
                                      "existingCommand": existing,
                                      "command": command_id})
        self.shortcut_overrides[component][command_id] = normalized
        self._emit("shortcut.customized", component=component, command=command_id,
                   combo=normalized)
        return ok(component=component, command=command_id, combo=normalized,
                  shortcuts=self.shortcuts(component, normalize=True),
                  stateOnly=True, keymapApplied=False)

    def reset_shortcut(self, component, command_id=None):
        if component not in COMPONENTS:
            return self._err("invalid_request", "unknown component %r" % (component,),
                             reason="unknown_component")
        if command_id is None:
            self.shortcut_overrides[component] = {}
        else:
            self.shortcut_overrides[component].pop(command_id, None)
        return ok(component=component, shortcuts=self.shortcuts(component, normalize=True))

    def shortcut_conflicts(self, component=None, against_shell=True):
        comps = [component] if component else list(COMPONENTS)
        out = []
        for comp in comps:
            if comp not in COMPONENTS:
                continue
            current = self.shortcuts(comp, normalize=True) or {}
            if against_shell:
                for combo, cid in sorted(current.items()):
                    shell_cmd = SHELL_DEFAULT_SHORTCUTS.get(combo)
                    if shell_cmd is None:
                        continue
                    desc = COMMANDS.get(cid) or {}
                    if desc.get("route") == "shell" and desc.get("shellCommand") == shell_cmd:
                        continue
                    out.append({"component": comp, "combo": combo,
                                "wpsCommand": cid, "shellCommand": shell_cmd,
                                "resolution": "component-scoped in WPS config; shell global keymap is not overwritten"})
        return out

    def resolve_shortcut(self, component, combo):
        if component not in COMPONENTS:
            return self._err("invalid_request", "unknown component %r" % (component,),
                             reason="unknown_component")
        try:
            norm = _normalize_combo(combo)
        except ValueError as exc:
            return self._err("validation_failed", str(exc), reason="invalid_shortcut")
        cid = (self.shortcuts(component, normalize=True) or {}).get(norm)
        if cid is None:
            return self._err("not_found", "shortcut %s is not bound in %s" % (norm, component),
                             reason="shortcut_not_bound",
                             details={"component": component, "combo": norm})
        desc_res = self.commands(cid)
        return ok(component=component, combo=norm, commandId=cid,
                  command=desc_res.get("command") if desc_res.get("ok") else None)

    # ---------------- catalog / capability differences ----------------
    def commands(self, command_id=None, component=None):
        if command_id is not None:
            desc = COMMANDS.get(command_id)
            if desc is None:
                return self._err("not_found", "unknown command %r" % (command_id,),
                                 reason="unknown_command",
                                 details={"command": command_id})
            return ok(command=copy.deepcopy(dict(desc, id=command_id)))
        items = []
        for cid, desc in COMMANDS.items():
            if component is not None and desc["component"] not in (component, "common"):
                continue
            item = copy.deepcopy(desc)
            item["id"] = cid
            items.append(item)
        return ok(count=len(items), commands=items)

    def capabilities(self, component=None):
        items = []
        for cap_id, desc in CAPABILITIES.items():
            if component is not None and desc["component"] not in (component, "common"):
                continue
            item = copy.deepcopy(desc)
            item["id"] = cap_id
            items.append(item)
        return items

    def capability_diff(self):
        entries = self.capabilities()
        by_status = {}
        by_route = {}
        by_component = {}
        for e in entries:
            by_status[e["status"]] = by_status.get(e["status"], 0) + 1
            by_route[e["route"]] = by_route.get(e["route"], 0) + 1
            by_component.setdefault(e["component"], {}).setdefault(e["status"], 0)
            by_component[e["component"]][e["status"]] += 1
        return {
            "schemaVersion": SCHEMA_VERSION,
            "contractVersion": CONTRACT_VERSION,
            "summary": {"capabilities": len(entries), "byStatus": by_status,
                        "byRoute": by_route, "byComponent": by_component,
                        "commands": len(COMMANDS),
                        "profiles": sum(len(v) for v in TOOLBAR_PROFILES.values())},
            "entries": entries,
            "fontFallbacks": copy.deepcopy(FONT_FALLBACKS),
            "unverifiedExternal": self.unverified_external_report(),
            "shellShortcutConflicts": self.shortcut_conflicts(),
            "catalogValidation": copy.deepcopy(VALIDATION),
        }

    def unverified_external_report(self):
        return {
            "verified": False,
            "policy": "headless boundary: no WPS/GUI launch, no WPS user config/data read or write, no real WPS reopen claimed",
            "softwareStatement": "WPS Office 12.1.25205 is present per owner/handoff environment note (proprietary GUI-only); this card did not launch or inspect it",
            "components": copy.deepcopy(UNVERIFIED_EXTERNAL),
        }

    def describe(self):
        return {
            "schemaVersion": SCHEMA_VERSION, "contractVersion": CONTRACT_VERSION,
            "components": list(COMPONENTS),
            "validation": copy.deepcopy(VALIDATION),
            "capabilitySummary": self.capability_diff()["summary"],
            "activeComponent": self.active_component,
            "activeToolbar": dict(self.active_toolbar),
            "storageLayer": False,
            "sessionCount": len(self.sessions),
            "headless": True,
        }

    # ---------------- WPS adapter shims (no storage) ----------------
    def font_substitution(self, requested="宋体", available_fonts=None):
        if not isinstance(requested, str) or not requested.strip():
            return self._err("invalid_request", "requested font must be a non-empty string",
                             reason="invalid_font")
        requested = requested.strip()
        declared = FONT_FALLBACKS.get(requested)
        if declared is None:
            chain = [requested, "PingFang SC", "sans-serif"]
            declaredKnown = False
        else:
            chain = list(declared)
            declaredKnown = True
        if available_fonts is None:
            resolved = requested
            substituted = False
            check = "unverified_headless_no_os_font_inspection"
            available = None
            note = "availability not checked; call with availableFonts from caller to inspect substitution"
        else:
            available = [str(x) for x in available_fonts]
            avail_set = set(available)
            check = "caller_supplied_font_set"
            if requested in avail_set:
                resolved = requested
                substituted = False
            else:
                resolved = None
                for candidate in chain:
                    if candidate in avail_set:
                        resolved = candidate
                        break
                if resolved is None:
                    resolved = chain[-1]
                substituted = resolved != requested
            note = "preview-level fallback resolution; no OS font or WPS render check"
        return ok(requested=requested, declaredKnown=declaredKnown,
                  fallbackChain=chain, availableFonts=available,
                  resolved=resolved, substituted=substituted,
                  availabilityCheck=check, mechanism="wps-config-font-fallback",
                  stylesUntouched=True, note=note)

    def _apply_paragraph_indent(self, session, params):
        if session is None:
            return self._err("invalid_request", "word session is not attached",
                             reason="session_unavailable", details={"component": "word"})
        block_id = params.get("block_id") or params.get("blockId")
        if not block_id:
            return self._err("invalid_request", "block_id is required for paragraph indent",
                             reason="missing_block_id")
        chars = params.get("chars", 2)
        if isinstance(chars, bool) or not isinstance(chars, int) or not (1 <= chars <= 4):
            return self._err("validation_failed", "chars must be an integer in 1..4",
                             reason="invalid_indent_chars")
        before = session.paragraph_text(block_id)
        if before is None:
            return self._err("not_found", "paragraph %r not found" % (block_id,),
                             reason="paragraph_not_found",
                             details={"blockId": block_id})
        cur = session.set_cursor(block_id, 0)
        if not cur.get("ok"):
            return cur
        prefix = "\u3000" * chars
        ins = session.insert_text(prefix)
        if not ins.get("ok"):
            return ins
        after = session.paragraph_text(block_id)
        return ok(component="word", command="word.paragraph.indent",
                  route="wps-adapter", usesPublicApi="MOD-F DocumentSession.set_cursor + DocumentSession.insert_text",
                  blockId=block_id, chars=chars, insertedText=prefix,
                  beforeText=before, paragraphText=after,
                  documentVersion=ins.get("documentVersion"),
                  status="limited_degradation",
                  note="MOD-F has no native paragraph indent; prepended U+3000 spaces as an undoable text edit")

    def _sheet_quick_sum(self, session, params):
        if session is None:
            return self._err("invalid_request", "sheet session is not attached",
                             reason="session_unavailable", details={"component": "sheet"})
        sel = session.selection_info()
        range_text = params.get("range") or sel.get("range")
        sheet = params.get("sheet") or sel.get("sheet")
        try:
            r0, c0, r1, c1 = _parse_bounds(range_text)
        except ValueError as exc:
            return self._err("invalid_ref", str(exc), reason="invalid_ref",
                             details={"range": range_text})
        normalized = _bounds_to_a1(r0, c0, r1, c1)
        numeric = []
        skipped = 0
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                addr = "%s%d" % (_index_to_col(c), r)
                cell_res = session.get_cell(addr, sheet)
                if not cell_res.get("ok"):
                    return cell_res
                value = cell_res.get("value")
                vtype = cell_res.get("valueType")
                if _is_number(value):
                    numeric.append({"cell": addr, "value": value, "valueType": vtype})
                else:
                    skipped += 1
        values = [item["value"] for item in numeric]
        total = sum(values) if values else 0
        count = len(values)
        result = ok(component="sheet", command="sheet.quickSum", route="wps-adapter",
                    usesPublicApi="MOD-A GridSession.selection_info/get_cell/edit_cell",
                    range=normalized, sheet=sheet, sum=total, count=count,
                    average=(float(total) / count if count else None),
                    min=(min(values) if values else None),
                    max=(max(values) if values else None),
                    numericCells=numeric, skippedNonNumeric=skipped,
                    selection=sel, inserted=None, status="limited_degradation",
                    note="reads selection via MOD-A public get_cell; optional =SUM(range) insertion via edit_cell; selection/preferences untouched")
        if params.get("insert"):
            if count == 0:
                return self._err("validation_failed", "selection has no numeric cells to sum",
                                 reason="no_numeric_cells",
                                 details={"range": normalized, "sheet": sheet})
            target = (params.get("target") or params.get("targetCell")
                      or params.get("target_cell")
                      or ("%s%d" % (_index_to_col(c0), r1 + 1)))
            try:
                _parse_cell(target)
            except ValueError as exc:
                return self._err("invalid_ref", str(exc), reason="invalid_target_cell",
                                 details={"target": target})
            formula = "=SUM(%s)" % normalized
            edit = session.edit_cell(target, formula, sheet=sheet)
            if not edit.get("ok"):
                return edit
            cell_info = session.get_cell(target, sheet)
            result["inserted"] = {
                "cell": target, "formula": formula,
                "value": cell_info.get("value"),
                "valueType": cell_info.get("valueType"),
                "record": copy.deepcopy(cell_info.get("record")),
                "revision": edit.get("nextRev"),
                "transactionId": edit.get("transactionId"),
                "changedRange": edit.get("changedRange"),
            }
            result["selectionAfter"] = session.selection_info()
        return result

    # ---------------- editor public-API routing ----------------
    def _pick(self, params, names):
        return {k: params[k] for k in names if k in params}

    def _exec_word(self, command_id, params, session):
        if command_id == "word.insert.text":
            block_id = params.get("block_id") or params.get("blockId")
            if block_id is not None:
                cur = session.set_cursor(block_id, int(params.get("offset", 0)))
                if not cur.get("ok"):
                    return cur
            text = params.get("text", "")
            return session.insert_text(text)
        if command_id == "word.cursor.set":
            block_id = params.get("block_id") or params.get("blockId")
            if not block_id:
                return self._err("invalid_request", "block_id is required", reason="missing_block_id")
            return session.set_cursor(block_id, int(params.get("offset", 0)))
        if command_id == "word.paragraph.insert":
            kwargs = self._pick(params, ("text", "style", "after_block_id",
                                         "page_break_before", "bookmark"))
            kwargs.setdefault("text", "")
            kwargs.setdefault("style", "Normal")
            return session.insert_paragraph(**kwargs)
        if command_id == "word.style.define":
            if "name" not in params:
                return self._err("invalid_request", "name is required", reason="missing_style_name")
            kwargs = self._pick(params, ("based_on", "font_size", "bold", "italic", "level",
                                         "keep_with_next", "page_break_before"))
            return session.define_style(params["name"], **kwargs)
        if command_id == "word.style.apply":
            if "block_id" not in params or "style" not in params:
                return self._err("invalid_request", "block_id and style are required",
                                 reason="missing_style_params")
            return session.set_paragraph_style(params["block_id"], params["style"])
        if command_id == "word.style.resolve":
            try:
                resolved = session.resolve_style(params.get("style", "Normal"))
            except ValueError as exc:
                return self._err("validation_failed", str(exc), reason="style_not_found")
            return ok(component="word", command=command_id, route="mod-f",
                      style=params.get("style", "Normal"), resolved=resolved)
        if command_id == "word.style.bold":
            block_id = params.get("block_id") or params.get("blockId")
            if not block_id:
                return self._err("invalid_request", "block_id is required", reason="missing_block_id")
            defined = session.define_style("WpsStrong", based_on="Normal", bold=True)
            if not defined.get("ok"):
                return defined
            res = session.set_paragraph_style(block_id, "WpsStrong")
            if res.get("ok"):
                res["definedStyle"] = "WpsStrong"
                res["resolved"] = session.resolve_style("WpsStrong")
            return res
        if command_id == "word.page.break":
            return session.insert_page_break(params.get("after_block_id"))
        if command_id == "word.comment.add":
            kwargs = self._pick(params, ("target_block_id", "text", "author", "initials", "date"))
            if "target_block_id" not in kwargs or "text" not in kwargs:
                return self._err("invalid_request", "target_block_id and text are required",
                                 reason="missing_comment_params")
            return session.add_comment(**kwargs)
        if command_id == "word.preview.pagination":
            layout = session.layout()
            if isinstance(layout, dict) and layout.get("ok") is False:
                return layout
            return ok(component="word", command=command_id, route="mod-f",
                      layout=layout, pageCount=layout.get("pageCount"),
                      pages=layout.get("pages"), blockSpans=layout.get("blockSpans"),
                      tableSplits=layout.get("tableSplits"),
                      paragraphOrder=session.paragraph_order(),
                      layoutEngine="MOD-F deterministic line estimate")
        if command_id == "word.field.insert":
            if "binding" not in params:
                return self._err("invalid_request", "binding is required", reason="missing_binding")
            kwargs = self._pick(params, ("frozen", "field_name", "label", "style",
                                         "after_block_id", "in_paragraph_id", "decimals",
                                         "field_id"))
            return session.insert_field(copy.deepcopy(params["binding"]), **kwargs)
        if command_id == "word.graph.insert":
            if "graph_binding" not in params:
                return self._err("invalid_request", "graph_binding is required",
                                 reason="missing_graph_binding")
            kwargs = self._pick(params, ("frozen", "caption_title", "after_block_id",
                                         "width_emu", "height_emu", "bookmark"))
            return session.insert_graph(copy.deepcopy(params["graph_binding"]), **kwargs)
        if command_id == "word.dynamic.refresh":
            return session.refresh_dynamic()
        return self._err("unsupported_operation", "word command %r is not routed" % (command_id,),
                         reason="command_not_routed")

    def _exec_sheet(self, command_id, params, session):
        sheet = params.get("sheet")
        if command_id == "sheet.select.cell":
            if "cell" not in params:
                return self._err("invalid_request", "cell is required", reason="missing_cell")
            return session.select_cell(params["cell"], sheet=sheet)
        if command_id == "sheet.select.range":
            rng = params.get("range") or params.get("a1_range") or params.get("range_text")
            if not rng:
                return self._err("invalid_request", "range is required", reason="missing_range")
            return session.select_range(rng, sheet=sheet)
        if command_id == "sheet.select.extend":
            if "cell" not in params:
                return self._err("invalid_request", "cell is required", reason="missing_cell")
            return session.extend_selection_to(params["cell"], sheet=sheet)
        if command_id == "sheet.copy":
            return session.copy_selection(sheet) if sheet is not None else session.copy_selection()
        if command_id == "sheet.paste":
            target = params.get("target_cell") or params.get("targetCell")
            kwargs = {}
            if target is not None:
                kwargs["target_cell"] = target
            if sheet is not None:
                kwargs["sheet"] = sheet
            if "command_id" in params:
                kwargs["command_id"] = params["command_id"]
            return session.paste_clipboard(**kwargs)
        if command_id == "sheet.fill":
            if "source_range" not in params or "target_range" not in params:
                return self._err("invalid_request", "source_range and target_range are required",
                                 reason="missing_fill_ranges")
            kwargs = self._pick(params, ("source_range", "target_range", "command_id"))
            if sheet is not None:
                kwargs["sheet"] = sheet
            return session.fill_range(**kwargs)
        if command_id == "sheet.cell.edit":
            if "cell" not in params or "text" not in params:
                return self._err("invalid_request", "cell and text are required",
                                 reason="missing_cell_edit")
            kwargs = {"cell": params["cell"], "text": params["text"]}
            if sheet is not None:
                kwargs["sheet"] = sheet
            if "command_id" in params:
                kwargs["command_id"] = params["command_id"]
            return session.edit_cell(**kwargs)
        if command_id == "sheet.cell.set":
            if "cell" not in params or "value" not in params:
                return self._err("invalid_request", "cell and value are required",
                                 reason="missing_cell_set")
            kwargs = {"cell": params["cell"], "value": params["value"]}
            for k in ("value_type", "sheet", "command_id"):
                if k in params:
                    kwargs[k] = params[k]
            if sheet is not None:
                kwargs["sheet"] = sheet
            return session.set_cell_value(**kwargs)
        if command_id == "sheet.cell.get":
            if "cell" not in params:
                return self._err("invalid_request", "cell is required", reason="missing_cell")
            return session.get_cell(params["cell"], sheet=sheet)
        return self._err("unsupported_operation", "sheet command %r is not routed" % (command_id,),
                         reason="command_not_routed")

    def _exec_slides(self, command_id, params, session):
        if command_id == "slides.insert":
            kwargs = self._pick(params, ("index", "layout_id", "title", "body", "slide_id"))
            kwargs.setdefault("title", params.get("title", ""))
            kwargs.setdefault("body", params.get("body", ""))
            return session.insert_slide(**kwargs)
        if command_id == "slides.duplicate":
            if "slide_id" not in params:
                return self._err("invalid_request", "slide_id is required", reason="missing_slide_id")
            kwargs = self._pick(params, ("slide_id", "index"))
            return session.duplicate_slide(**kwargs)
        if command_id == "slides.move":
            if "slide_id" not in params or "to_index" not in params:
                return self._err("invalid_request", "slide_id and to_index are required",
                                 reason="missing_move_params")
            return session.move_slide(params["slide_id"], params["to_index"])
        if command_id == "slides.delete":
            if "slide_id" not in params:
                return self._err("invalid_request", "slide_id is required", reason="missing_slide_id")
            return session.delete_slide(params["slide_id"])
        if command_id == "slides.notes.set":
            if "slide_id" not in params or "text" not in params:
                return self._err("invalid_request", "slide_id and text are required",
                                 reason="missing_notes_params")
            return session.set_notes(params["slide_id"], params["text"])
        if command_id == "slides.select":
            if "shape_ids" not in params:
                return self._err("invalid_request", "shape_ids is required", reason="missing_shape_ids")
            return session.select_shapes(params["shape_ids"], mode=params.get("mode", "replace"))
        if command_id == "slides.align":
            if "align" not in params:
                return self._err("invalid_request", "align is required", reason="missing_align")
            kwargs = {"align": params["align"]}
            if "shape_ids" in params:
                kwargs["shape_ids"] = params["shape_ids"]
            return session.align_shapes(**kwargs)
        if command_id == "slides.distribute":
            kwargs = {"axis": params.get("axis", "horizontal")}
            if "shape_ids" in params:
                kwargs["shape_ids"] = params["shape_ids"]
            return session.distribute_shapes(**kwargs)
        if command_id == "slides.group":
            return session.group_shapes(params.get("shape_ids"))
        if command_id == "slides.ungroup":
            if "shape_id" not in params:
                return self._err("invalid_request", "shape_id is required", reason="missing_shape_id")
            return session.ungroup_shape(params["shape_id"])
        if command_id == "slides.text.set":
            for key in ("shape_id", "paragraph_id", "text"):
                if key not in params:
                    return self._err("invalid_request", "%s is required" % key,
                                     reason="missing_text_params")
            return session.set_paragraph_text(params["shape_id"], params["paragraph_id"], params["text"])
        if command_id == "slides.shape.add":
            if "slide_id" not in params:
                return self._err("invalid_request", "slide_id is required", reason="missing_slide_id")
            kwargs = self._pick(params, ("shape_type", "x", "y", "width", "height", "text",
                                         "paragraphs", "name", "fill", "line", "geometry", "style"))
            kwargs["slide_id"] = params["slide_id"]
            return session.add_shape(**kwargs)
        if command_id == "slides.chart.paste":
            if "slide_id" not in params or "graph_binding" not in params:
                return self._err("invalid_request", "slide_id and graph_binding are required",
                                 reason="missing_chart_params")
            kwargs = self._pick(params, ("x", "y", "width", "height", "frozen", "name"))
            kwargs["slide_id"] = params["slide_id"]
            kwargs["graph_binding"] = copy.deepcopy(params["graph_binding"])
            return session.paste_chart(**kwargs)
        if command_id == "slides.chart.publish":
            if "payload" not in params:
                return self._err("invalid_request", "payload is required", reason="missing_payload")
            return session.publish_source(copy.deepcopy(params["payload"]))
        if command_id == "slides.chart.refresh":
            return session.refresh_dynamic()
        if command_id == "slides.chart.locate":
            if "shape_id" not in params:
                return self._err("invalid_request", "shape_id is required", reason="missing_shape_id")
            return session.locate_chart(params["shape_id"])
        return self._err("unsupported_operation", "slides command %r is not routed" % (command_id,),
                         reason="command_not_routed")

    # ---------------- IME guard & command execution ----------------
    def _ime_guard(self, command_id):
        shell = self.shell
        if shell is None:
            return None
        ime = getattr(shell, "ime", None)
        if isinstance(ime, dict) and ime.get("active"):
            if hasattr(shell, "suppress"):
                res = shell.suppress("ime_composing", command=command_id)
                res = dict(res)
                res["wpsCommand"] = command_id
                return res
            return ok(handled=False, suppressed=True, reason="ime_composing",
                      command=command_id, wpsCommand=command_id)
        return None

    def _enrich(self, res, command_id, component, route):
        if not isinstance(res, dict):
            return ok(component=component, command=command_id, route=route, result=res)
        if res.get("ok") is False:
            return res
        out = dict(res)
        out.setdefault("wpsCommand", command_id)
        out.setdefault("wpsComponent", component)
        out.setdefault("wpsRoute", route)
        return out

    def execute(self, command_id, component=None, **params):
        desc = COMMANDS.get(command_id)
        if desc is None:
            return self._err("invalid_request", "unknown WPS command %r" % (command_id,),
                             reason="unknown_command",
                             details={"command": command_id})
        declared_comp = desc["component"]
        if declared_comp != "common":
            if component is not None and component != declared_comp:
                return self._err("validation_failed",
                                 "command %s belongs to %s, not %s"
                                 % (command_id, declared_comp, component),
                                 reason="component_mismatch",
                                 details={"command": command_id,
                                          "expectedComponent": declared_comp,
                                          "component": component})
            comp = declared_comp
        else:
            if component is None:
                self.sync_active_component()
            comp = component or self.active_component
            if comp not in COMPONENTS:
                return self._err("invalid_request", "unknown component %r" % (comp,),
                                 reason="unknown_component")
        # IME composition guard applies to every WPS command (toolbar/menu/route)
        guard = self._ime_guard(command_id)
        if guard is not None:
            guard["wpsComponent"] = comp
            return guard
        status = desc.get("status")
        route = desc.get("route")
        if status in UNSUPPORTED_STATUSES or route in ("unsupported", "external"):
            feature = ("external_wps_reopen" if route == "external"
                       else desc.get("capability") or command_id)
            reason = desc.get("reason") or ("external_wps_unverified" if route == "external"
                                            else "unsupported_capability")
            msg = ("WPS 原软件重开在本卡无头边界内未验证（不启动 WPS/GUI，不读取用户配置）"
                   if route == "external"
                   else "%s 在 WPS 兼容配置中显式不支持：%s" % (desc["label"], desc.get("note", "")))
            return self._err("unsupported_capability", msg, reason=reason,
                             details={"component": comp, "command": command_id,
                                      "capability": desc.get("capability"),
                                      "feature": feature, "status": status,
                                      "note": desc.get("note"),
                                      "externalReport": (self.unverified_external_report()
                                                         if route == "external" else None)},
                             recoverable=False, actions=("none",))
        if route == "shell":
            if self.shell is None:
                return self._err("invalid_request", "SHELL-01 host is not attached",
                                 reason="host_unavailable",
                                 details={"command": command_id,
                                          "shellCommand": desc.get("shellCommand")})
            res = self.shell.dispatch_command(desc["shellCommand"], source="wps")
            self.sync_active_component()
            return self._enrich(res, command_id, comp, route)
        if route == "wps-adapter":
            if command_id in ("word.toolbar.switch", "sheet.toolbar.switch", "slides.toolbar.switch"):
                profile = params.get("profile") or params.get("profileId") or params.get("profile_id")
                if not profile:
                    return self._err("invalid_request", "profile is required",
                                     reason="missing_profile")
                res = self.switch_toolbar(comp, profile)
                return self._enrich(res, command_id, comp, route)
            if command_id == "word.paragraph.indent":
                res = self._apply_paragraph_indent(self.sessions.get("word"), params)
                return self._enrich(res, command_id, comp, route)
            if command_id == "word.font.substitution":
                requested = params.get("requested") or params.get("font") or "宋体"
                avail = params.get("availableFonts")
                if avail is None:
                    avail = params.get("available_fonts")
                res = self.font_substitution(requested, avail)
                return self._enrich(res, command_id, comp, route)
            if command_id == "sheet.quickSum":
                res = self._sheet_quick_sum(self.sessions.get("sheet"), params)
                return self._enrich(res, command_id, comp, route)
            if command_id == "common.about":
                res = ok(component=comp, command=command_id, route=route,
                         description=self.describe())
                return self._enrich(res, command_id, comp, route)
            return self._err("unsupported_operation",
                             "WPS adapter command %r is not implemented" % (command_id,),
                             reason="command_not_routed")
        if route in MODULE_ALIASES:
            session = self.sessions.get(comp)
            if session is None:
                return self._err("invalid_request", "%s session is not attached" % comp,
                                 reason="session_unavailable",
                                 details={"component": comp, "command": command_id})
            if route == "mod-f":
                res = self._exec_word(command_id, params, session)
            elif route == "mod-a":
                res = self._exec_sheet(command_id, params, session)
            else:
                res = self._exec_slides(command_id, params, session)
            return self._enrich(res, command_id, comp, route)
        return self._err("unsupported_operation", "unknown route %r" % (route,),
                         reason="unknown_route")

    # convenience alias used by UI/harness callers
    route_command = execute


__all__ = ["WpsConfigAdapter", "CONTRACT_VERSION", "SCHEMA_VERSION"]
