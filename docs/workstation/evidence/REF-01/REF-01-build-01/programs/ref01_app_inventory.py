#!/usr/bin/env python3
"""REF-01 参考配置静态登记探针（只读）。

只读取应用包内的 Info.plist、Resources 下的本地化目录名、包内插件目录与 jar 条目名。
不启动任何应用、不登录、不读取许可或收据内容、不读取用户偏好设置、最近文档与个人数据。
输出中的个人主目录一律替换为「用户应用目录」占位，不写绝对个人路径。
"""
import json
import plistlib
import sys
import zipfile
from pathlib import Path

SYS_APPS = Path("/Applications")
USER_APPS = Path.home() / "Applications"

# 13 个参考配置。WPS 三组件在 components 中分项登记。
PROFILES = [
    ("Excel", "Microsoft Excel", ["Microsoft Excel.app"]),
    ("WPS", "WPS Office", ["wpsoffice.app"], ["文字", "表格", "演示"]),
    ("Prism", "GraphPad Prism", ["Prism 9.app", "Prism.app"]),
    ("ImageJ", "ImageJ", ["ImageJ.app"]),
    ("Fiji", "Fiji", ["Fiji.app", "Fiji-nojre.app"]),
    ("Origin", "Origin", ["Origin.app", "OriginPro.app"]),
    ("Word", "Microsoft Word", ["Microsoft Word.app"]),
    ("PowerPoint", "Microsoft PowerPoint", ["Microsoft PowerPoint.app"]),
    ("FlowJo", "FlowJo", ["FlowJo.app"]),
    ("SPSS", "IBM SPSS Statistics", ["IBM SPSS Statistics.app", "SPSS Statistics.app"]),
    ("EndNote", "EndNote", ["EndNote.app", "EndNote 21.app"]),
    ("Zotero", "Zotero", ["Zotero.app"]),
    ("Illustrator", "Adobe Illustrator", ["Adobe Illustrator 2025.app", "Adobe Illustrator.app"]),
]


def locate(candidates):
    for name in candidates:
        p = SYS_APPS / name
        if p.is_dir():
            return p, "系统应用目录"
    for name in candidates:
        p = USER_APPS / name
        if p.is_dir():
            return p, "用户应用目录"
    return None, ""


def read_plist(bundle):
    f = bundle / "Contents" / "Info.plist"
    if not f.is_file():
        return {}
    return plistlib.loads(f.read_bytes())


def doc_types(info):
    out = []
    for t in info.get("CFBundleDocumentTypes") or []:
        exts = t.get("CFBundleTypeExtensions") or []
        out.append({"name": t.get("CFBundleTypeName"), "extensions": list(exts)})
    return out


def localizations(bundle):
    res = bundle / "Contents" / "Resources"
    if not res.is_dir():
        return []
    return sorted(p.name[:-6] for p in res.iterdir() if p.is_dir() and p.name.endswith(".lproj"))


def bundle_plugins(bundle):
    """只列包内插件目录名与条目名，不解包、不执行。"""
    found = []
    for rel in ("Contents/PlugIns", "Contents/Library/PlugIns", "Contents/Resources/plugins"):
        d = bundle / rel
        if d.is_dir():
            names = sorted(x.name for x in d.iterdir())
            found.append({"dir": rel, "count": len(names), "names": names[:60]})
    return found


def jar_entries(bundle, limit=80):
    """ImageJ 的内置插件以 jar 条目形式存在，只读条目名。"""
    out = []
    for jar in sorted(bundle.glob("Contents/Java/*.jar")):
        try:
            with zipfile.ZipFile(jar) as z:
                names = z.namelist()
        except (zipfile.BadZipFile, OSError):
            continue
        plugins = sorted(n for n in names if n.startswith("plugins/") and n.endswith(".class"))
        builtin = sorted(n for n in names if n.startswith("ij/plugin/") and n.endswith(".class"))
        macros = sorted(n for n in names if n.startswith("macros/"))
        out.append({
            "jar": jar.name,
            "entries_total": len(names),
            "plugins_class_count": len(plugins),
            "plugins_sample": plugins[:limit],
            "builtin_ij_plugin_class_count": len(builtin),
            "builtin_ij_plugin_sample": builtin[:limit],
            "macros_count": len(macros),
            "macros_sample": macros[:limit],
        })
    return out


def wps_components(info):
    """按包内资源与声明的私有扩展名区分三组件，不启动、不猜测授权。"""
    exts = set()
    for t in doc_types(info):
        for e in t["extensions"]:
            exts.add(e.lower())
    return [
        {"component": "文字", "private_ext": ["wps", "wpt"],
         "res_markers": ["res/wpsentries.kuip", "res/wpscommon.kuip"],
         "declared": sorted(x for x in ("wps", "wpt") if x in exts)},
        {"component": "表格", "private_ext": ["et", "ett"],
         "res_markers": ["res/etentries.kuip", "res/etcommon.kuip"],
         "declared": sorted(x for x in ("et", "ett") if x in exts)},
        {"component": "演示", "private_ext": ["dps", "dpt"],
         "res_markers": ["res/wppentries.kuip", "res/wppcommon.kuip"],
         "declared": sorted(x for x in ("dps", "dpt") if x in exts)},
    ]


def main():
    result = {"probes": []}
    for entry in PROFILES:
        pid, product, candidates = entry[0], entry[1], entry[2]
        comps = entry[3] if len(entry) > 3 else None
        bundle, where = locate(candidates)
        rec = {
            "profile_id": pid,
            "product": product,
            "candidates": candidates,
            "installed": bundle is not None,
            "location_class": where,
            "bundle_name": bundle.name if bundle else "",
        }
        if bundle is not None:
            info = read_plist(bundle)
            res = bundle / "Contents" / "Resources"
            rec.update({
                "bundle_id": info.get("CFBundleIdentifier"),
                "short_version": info.get("CFBundleShortVersionString"),
                "build_version": info.get("CFBundleVersion"),
                "executable": info.get("CFBundleExecutable"),
                "min_system": info.get("LSMinimumSystemVersion"),
                "development_region": info.get("CFBundleDevelopmentRegion"),
                "doc_type_count": len(doc_types(info)),
                "doc_types": doc_types(info)[:60],
                "uti_imported": len(info.get("UTImportedTypeDeclarations") or []),
                "uti_exported": len(info.get("UTExportedTypeDeclarations") or []),
                "localizations": localizations(bundle),
                "bundle_plugins": bundle_plugins(bundle),
                "jar_entries": jar_entries(bundle),
                "has_mas_receipt": (bundle / "Contents" / "_MASReceipt").exists(),
                "license_state": "未核验（不启动、不登录、不读取许可文件）",
            })
            if comps:
                rec["components"] = wps_components(info)
                rec["component_note"] = "三组件共用同一可执行文件与同一包，按私有扩展名与包内资源区分；本卡不启动"
                extra = sorted(p.name for p in (res / "office6").iterdir()) if (res / "office6").is_dir() else []
                rec["office6_top_level_count"] = len(extra)
                rec["endnote_resource_dir"] = (res / "office6" / "endnote").is_dir()
        result["probes"].append(rec)

    json.dump(result, sys.stdout, ensure_ascii=False, indent=1, sort_keys=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
