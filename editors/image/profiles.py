"""Internal configuration profiles for MOD-D: ImageJ classic vs Fiji.

These are explicitly INTERNAL headless configuration profiles, not live application
acceptance.  ImageJ is installed but not launched; Fiji is not installed; no GUI/process
is started.  Both profiles share raw pixel/ROI/calibration semantics; they differ in
display output bit depth and frame/channel capability.
"""
from __future__ import annotations

import copy

PUBLIC_CALIBRATION = {
    "pixelWidth": 1.0, "pixelHeight": 1.0, "pixelArea": 1.0,
    "unit": "um", "unitLabel": "µm",
    "axes": ["x-right", "y-down"], "origin": "top-left pixel edge",
}
COMMON_METRICS = ["areaPx", "areaUm2", "mean", "min", "max", "stdDev",
                  "integratedDensity", "sum"]
COMMON_STATUS = ("内部配置档（无头模拟），非实机 ImageJ/Fiji 验收；计算引擎为隔离目录 ImageJ1 1.54p headless helper；"
                 "本机 ImageJ.app 1.53 未启动，Fiji 未安装；未启动任何 GUI/外部程序/插件。")

PROFILES = {
    "imagej-classic": {
        "profileId": "imagej-classic",
        "displayName": "ImageJ 经典配置档（内部模拟）",
        "referenceApplication": "ImageJ",
        "referenceKind": "internal-profile",
        "referenceStatus": COMMON_STATUS,
        "bitDepthModes": [8, 16],
        "displayBitDepth": 8,
        "displayMaxValue": 255,
        "defaultDisplay": {"strategy": "full-range", "brightness": 0.0,
                           "contrast": 1.0, "rotation": 0},
        "defaultCalibration": copy.deepcopy(PUBLIC_CALIBRATION),
        "supportedMetrics": list(COMMON_METRICS),
        "roiKinds": ["rectangle"],
        "displayRotationDegrees": [0, 90, 180, 270],
        "supportsFrameChannel": False,
        "frameChannelNote": "经典档仅记录默认 frame=0/channel=0；非 0 帧/通道请求显式 unsupported_capability",
        "capabilityNotes": [
            "8-bit display rendering (window/brightness/contrast mapped to 0..255)",
            "rectangle ROI measurement on raw grayscale 8/16-bit pixels",
            "calibration pixelWidth/pixelHeight physical area; display rotation does not affect measurement",
            "no frame/channel stack switching (defaults only)",
        ],
    },
    "fiji": {
        "profileId": "fiji",
        "displayName": "Fiji 配置档（内部模拟）",
        "referenceApplication": "Fiji",
        "referenceKind": "internal-profile",
        "referenceStatus": COMMON_STATUS,
        "bitDepthModes": [8, 16],
        "displayBitDepth": 16,
        "displayMaxValue": 65535,
        "defaultDisplay": {"strategy": "full-range", "brightness": 0.0,
                           "contrast": 1.0, "rotation": 0},
        "defaultCalibration": copy.deepcopy(PUBLIC_CALIBRATION),
        "supportedMetrics": list(COMMON_METRICS),
        "roiKinds": ["rectangle"],
        "displayRotationDegrees": [0, 90, 180, 270],
        "supportsFrameChannel": True,
        "frameChannelNote": "支持记录非负 frame/channel 索引并随结果行保存（仅元数据/坐标维度，不实现真实堆栈像素加载）",
        "capabilityNotes": [
            "16-bit display rendering (window/brightness/contrast mapped to 0..65535)",
            "rectangle ROI measurement on raw grayscale 8/16-bit pixels",
            "calibration pixelWidth/pixelHeight physical area; display rotation does not affect measurement",
            "frame/channel metadata supported and stored on ROI measurements",
        ],
    },
}


def profile_by_id(profile_id):
    if profile_id not in PROFILES:
        raise ValueError("unknown image profile %r (supported: %s)" %
                         (profile_id, ", ".join(sorted(PROFILES))))
    return copy.deepcopy(PROFILES[profile_id])


def list_profiles():
    return [copy.deepcopy(PROFILES[k]) for k in sorted(PROFILES)]


def profile_ids():
    return sorted(PROFILES.keys())


__all__ = ["PROFILES", "PUBLIC_CALIBRATION", "list_profiles", "profile_by_id",
           "profile_ids"]
