"""Image editor session (MOD-D): viewer/ROI/calibration/results orchestration over ImageJ1.

The editor itself has no filesystem/GUI/ImageJ imports: all pixel loading, hashing,
display rendering, ROI measurement, threshold/particle analysis are delegated through
the injected image_engine port (adapters.imagej.ImageJEngine in production/tests).
Display adjustments are view state only and never modify raw pixels.
"""
from __future__ import annotations

import copy
import math

from .envelope import CONTRACT_VERSION, error_response, ok
from .profiles import profile_by_id

SESSION_SCHEMA = "image.session.v1"
METHOD = "imagej.measure_roi"
COORDINATE_SYSTEM = {
    "origin": "top-left",
    "xAxis": "right",
    "yAxis": "down",
    "unit": "pixel",
    "boundsMode": "x>=0,y>=0,x+w<=imageWidth,y+h<=imageHeight",
    "pixelConvention": "integer grid; pixel (x,y) covers [x,x+1) x [y,y+1)",
}
RESULT_COLUMNS = [
    "rowId", "sequence", "label", "imageFile", "imageId", "imageVersion", "profile",
    "roiId", "roiKind", "roi", "x", "y", "width", "height", "areaPx", "areaUm2", "mean",
    "stdDev", "min", "max", "intDen", "rawIntDen", "unitLabel", "frame", "channel",
    "calibration", "coordinateSystem",
]


class ImageSessionError(RuntimeError):
    def __init__(self, response):
        self.response = response
        super().__init__("image session error")


def _norm_calibration(cal):
    if not isinstance(cal, dict):
        return {"pixelWidth": 1.0, "pixelHeight": 1.0, "pixelArea": 1.0,
                "unit": "um", "unitLabel": "µm", "imagejUnit": "um",
                "axes": ["x-right", "y-down"], "origin": "top-left pixel edge"}
    pw = float(cal.get("pixelWidth", 1.0))
    ph = float(cal.get("pixelHeight", 1.0))
    raw_unit = cal.get("unit")
    if raw_unit in ("um", "µm", "μm"):
        unit, label = "um", "µm"
    else:
        unit = raw_unit or "pixel"
        label = cal.get("unitLabel") or unit
    return {
        "pixelWidth": pw,
        "pixelHeight": ph,
        "pixelArea": float(cal.get("pixelArea", pw * ph)),
        "unit": unit,
        "unitLabel": label,
        "imagejUnit": raw_unit,
        "axes": ["x-right", "y-down"],
        "origin": "top-left pixel edge",
    }


class ImageSession:
    def __init__(self, session_id="image-session", image_id="img-s1", display_name="Untitled",
                 image=None, image_engine=None, profile="imagej-classic", asset_id=None):
        if not isinstance(image, dict):
            raise ValueError("ImageSession requires an opened image metadata object")
        for key in ("width", "height", "bitDepth", "rawPixelHash"):
            if key not in image:
                raise ValueError("image metadata missing %r" % (key,))
        self.profile_id = profile
        self.profile = profile_by_id(profile)
        self.session_id = session_id
        self.image_id = image_id
        self.engine_image_id = image.get("imageId") or image_id
        self.asset_id = asset_id or ("asset:image:" + image_id)
        self.image_engine = image_engine
        self.width = int(image["width"])
        self.height = int(image["height"])
        self.bit_depth = int(image["bitDepth"])
        if self.bit_depth not in (8, 16):
            raise ValueError("unsupported image bit depth %r" % (self.bit_depth,))
        self.title = image.get("title") or display_name
        self.display_name = display_name or self.title
        self.source_path = image.get("sourcePath")
        self.pixel_hash = image["rawPixelHash"]
        self.initial_pixel_hash = self.pixel_hash
        self.image_version_counter = 1
        self.image_version = "r1"
        self.calibration = _norm_calibration(image.get("calibration"))
        self.display = {
            "windowLow": 0,
            "windowHigh": (1 << self.bit_depth) - 1,
            "brightness": 0.0,
            "contrast": 1.0,
            "rotation": 0,
        }
        self.frame = 0
        self.channel = 0
        self.rois = {}
        self.roi_order = []
        self.active_roi_id = None
        self.results = []
        self.result_counter = 0
        self.request_counter = 0
        self.trace_seq = 0
        self.history = []
        self.display_steps = []
        self.pixel_steps = []
        self.measurement_engine_info = {
            "imagejVersion": image.get("imagejVersion"),
            "processorClass": image.get("processorClass"),
            "engine": "ImageJ1 headless helper via adapters.imagej",
        }

    # ---------------- open helpers ----------------
    @classmethod
    def open_image_file(cls, image_engine, path, session_id="image-session",
                        image_id="img-s1", display_name=None, profile="imagej-classic",
                        asset_id=None):
        profile_by_id(profile)
        if image_engine is None or not callable(getattr(image_engine, "open_image_file", None)):
            raise ImageSessionError(error_response(
                "invalid_request", "no image engine attached", reason="no_image_engine",
                trace_id="image-editor"))
        res = image_engine.open_image_file(str(path), image_id, display_name=display_name)
        if not res.get("ok"):
            raise ImageSessionError(res)
        return cls(session_id=session_id, image_id=image_id, display_name=display_name,
                   image=res.get("image"), image_engine=image_engine, profile=profile,
                   asset_id=asset_id)

    @classmethod
    def open_image_bytes(cls, image_engine, data, session_id="image-session",
                         image_id="img-s1", display_name=None, profile="imagej-classic",
                         asset_id=None):
        profile_by_id(profile)
        if image_engine is None or not callable(getattr(image_engine, "open_image_bytes", None)):
            raise ImageSessionError(error_response(
                "invalid_request", "no image engine attached", reason="no_image_engine",
                trace_id="image-editor"))
        res = image_engine.open_image_bytes(data, image_id, display_name=display_name)
        if not res.get("ok"):
            raise ImageSessionError(res)
        return cls(session_id=session_id, image_id=image_id, display_name=display_name,
                   image=res.get("image"), image_engine=image_engine, profile=profile,
                   asset_id=asset_id)

    # ---------------- helpers ----------------
    def _trace(self):
        self.trace_seq += 1
        return "image-editor-%04d" % self.trace_seq

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions, trace_id=self._trace())

    def _max_value(self):
        return (1 << self.bit_depth) - 1

    def _record_history(self, kind, details):
        entry = {
            "seq": len(self.history) + 1,
            "kind": kind,
            "details": copy.deepcopy(details),
            "imageVersion": self.image_version,
            "rawPixelHash": self.pixel_hash,
            "display": copy.deepcopy(self.display),
            "calibration": copy.deepcopy(self.calibration),
        }
        self.history.append(entry)
        return entry

    def _display_error(self, reason, message, details=None):
        return self._err("validation_failed", message, reason=reason,
                         details=details or {}, recoverable=True, actions=("reload",))

    def _validate_display(self, low, high, brightness, contrast, rotation):
        if isinstance(low, bool) or isinstance(high, bool) \
                or not isinstance(low, (int, float)) or not isinstance(high, (int, float)) \
                or not math.isfinite(float(low)) or not math.isfinite(float(high)):
            return self._display_error("invalid_display_window", "window bounds must be finite numbers")
        if low < 0 or high > self._max_value() or not (low < high):
            return self._display_error("invalid_display_window",
                                       "display window must satisfy 0 <= low < high <= max",
                                       {"low": low, "high": high, "max": self._max_value()})
        if isinstance(brightness, bool) or not isinstance(brightness, (int, float)) \
                or not math.isfinite(float(brightness)) or not (-1.0 <= float(brightness) <= 1.0):
            return self._display_error("invalid_brightness", "brightness must be in [-1, 1]",
                                       {"brightness": brightness})
        if isinstance(contrast, bool) or not isinstance(contrast, (int, float)) \
                or not math.isfinite(float(contrast)) or not (0.1 <= float(contrast) <= 4.0):
            return self._display_error("invalid_contrast", "contrast must be in [0.1, 4.0]",
                                       {"contrast": contrast})
        if isinstance(rotation, bool) or not isinstance(rotation, int):
            return self._display_error("invalid_display_rotation", "rotation must be integer degrees")
        rot = rotation % 360
        if rot not in (0, 90, 180, 270):
            return self._display_error("invalid_display_rotation",
                                       "rotation must be 0, 90, 180 or 270 degrees",
                                       {"rotation": rotation})
        if rot not in self.profile.get("displayRotationDegrees", [0, 90, 180, 270]):
            return self._err("unsupported_capability", "display rotation not supported by profile",
                             reason="display_rotation_not_supported",
                             details={"profile": self.profile_id, "rotation": rot})
        return None

    def _apply_display(self, kind, details, low=None, high=None, brightness=None,
                       contrast=None, rotation=None):
        cand_low = self.display["windowLow"] if low is None else low
        cand_high = self.display["windowHigh"] if high is None else high
        cand_bright = self.display["brightness"] if brightness is None else brightness
        cand_contrast = self.display["contrast"] if contrast is None else contrast
        cand_rot = self.display["rotation"] if rotation is None else rotation
        err = self._validate_display(cand_low, cand_high, cand_bright, cand_contrast, cand_rot)
        if err is not None:
            return err
        self.display = {
            "windowLow": cand_low if isinstance(cand_low, int) else float(cand_low),
            "windowHigh": cand_high if isinstance(cand_high, int) else float(cand_high),
            "brightness": float(cand_bright),
            "contrast": float(cand_contrast),
            "rotation": cand_rot % 360,
        }
        self._record_history(kind, details)
        self.display_steps.append({"step": len(self.display_steps) + 1, "kind": kind,
                                   "details": copy.deepcopy(details),
                                   "display": copy.deepcopy(self.display)})
        return ok(display=self.display_state(), rawPixelHash=self.pixel_hash,
                  imageVersion=self.image_version, changedRawPixels=False)

    # ---------------- observation ----------------
    def raw_pixel_hash(self):
        return self.pixel_hash

    def original_raw_pixel_hash(self):
        return self.initial_pixel_hash

    def display_state(self):
        return {
            **copy.deepcopy(self.display),
            "outputBitDepth": self.profile["displayBitDepth"],
            "displayMaxValue": self.profile["displayMaxValue"],
            "profile": self.profile_id,
            "rawPixelHash": self.pixel_hash,
            "imageVersion": self.image_version,
        }

    def get_calibration(self):
        return copy.deepcopy(self.calibration)

    def profile_capabilities(self):
        return copy.deepcopy(self.profile)

    def summary(self):
        return {
            "sessionId": self.session_id,
            "imageId": self.image_id,
            "displayName": self.display_name,
            "width": self.width,
            "height": self.height,
            "bitDepth": self.bit_depth,
            "profile": self.profile_id,
            "imageVersion": self.image_version,
            "rawPixelHash": self.pixel_hash,
            "originalRawPixelHash": self.initial_pixel_hash,
            "calibration": copy.deepcopy(self.calibration),
            "display": self.display_state(),
            "roiCount": len(self.rois),
            "activeRoiId": self.active_roi_id,
            "resultCount": len(self.results),
            "frame": self.frame,
            "channel": self.channel,
            "measurementEngine": copy.deepcopy(self.measurement_engine_info),
        }

    # ---------------- display (view state only) ----------------
    def set_display_window(self, low, high):
        return self._apply_display("display.window", {"windowLow": low, "windowHigh": high},
                                   low=low, high=high)

    def set_brightness_contrast(self, brightness=None, contrast=None):
        if brightness is None and contrast is None:
            return self._err("invalid_request", "brightness or contrast is required",
                             reason="invalid_display_parameters")
        return self._apply_display("display.brightness_contrast",
                                   {"brightness": brightness, "contrast": contrast},
                                   brightness=brightness, contrast=contrast)

    def adjust_brightness(self, delta):
        if isinstance(delta, bool) or not isinstance(delta, (int, float)) \
                or not math.isfinite(float(delta)):
            return self._display_error("invalid_brightness", "brightness delta must be a finite number")
        new_val = max(-1.0, min(1.0, self.display["brightness"] + float(delta)))
        return self._apply_display("display.adjust_brightness",
                                   {"delta": delta, "brightness": new_val},
                                   brightness=new_val)

    def adjust_contrast(self, factor):
        if isinstance(factor, bool) or not isinstance(factor, (int, float)) \
                or not math.isfinite(float(factor)) or float(factor) <= 0:
            return self._display_error("invalid_contrast", "contrast factor must be a positive finite number")
        new_val = max(0.1, min(4.0, self.display["contrast"] * float(factor)))
        return self._apply_display("display.adjust_contrast",
                                   {"factor": factor, "contrast": new_val},
                                   contrast=new_val)

    def rotate_display(self, degrees):
        if isinstance(degrees, bool) or not isinstance(degrees, int):
            return self._display_error("invalid_display_rotation", "rotation must be integer degrees")
        return self._apply_display("display.rotate", {"degrees": degrees},
                                   rotation=degrees)

    def reset_display(self):
        defaults = self.profile.get("defaultDisplay") or {}
        return self._apply_display(
            "display.reset", {"restored": True},
            low=0, high=self._max_value(),
            brightness=float(defaults.get("brightness", 0.0)),
            contrast=float(defaults.get("contrast", 1.0)),
            rotation=int(defaults.get("rotation", 0)))

    def render_display(self):
        if self.image_engine is None or not callable(getattr(self.image_engine, "render_display", None)):
            return self._err("invalid_request", "no image engine attached", reason="no_image_engine")
        res = self.image_engine.render_display(
            self.engine_image_id, self.display["windowLow"], self.display["windowHigh"],
            self.display["brightness"], self.display["contrast"],
            self.profile["displayBitDepth"], self.display["rotation"])
        if not res.get("ok"):
            return res
        if res.get("rawPixelHash") != self.pixel_hash:
            return self._err("validation_failed",
                             "ImageJ display render raw pixel hash does not match current image",
                             reason="raw_pixel_hash_changed",
                             details={"expected": self.pixel_hash, "actual": res.get("rawPixelHash")},
                             recoverable=True, actions=("reload",))
        return ok(display=copy.deepcopy(res.get("display")),
                  displayHash=res.get("displayHash"),
                  previewPath=res.get("previewPath"),
                  previewSha256=res.get("previewSha256"),
                  width=res.get("width"), height=res.get("height"),
                  outputBitDepth=res.get("outputBitDepth"),
                  rotation=res.get("rotation"),
                  rawPixelHash=res.get("rawPixelHash"),
                  imageVersion=self.image_version, changedRawPixels=False,
                  displayState=self.display_state())

    # ---------------- raw pixel modification (separate from display) ----------------
    def set_pixel(self, x, y, value):
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (x, y, value)):
            return self._err("invalid_request", "x/y/value must be integers", reason="invalid_pixel")
        if x < 0 or y < 0 or x >= self.width or y >= self.height \
                or value < 0 or value > self._max_value():
            return self._err("validation_failed", "pixel coordinates/value out of range",
                             reason="invalid_pixel", recoverable=True, actions=("reload",))
        if self.image_engine is None or not callable(getattr(self.image_engine, "set_pixel", None)):
            return self._err("invalid_request", "no image engine attached", reason="no_image_engine")
        res = self.image_engine.set_pixel(self.engine_image_id, x, y, value)
        if not res.get("ok"):
            return res
        old_version = self.image_version
        old_hash = self.pixel_hash
        new_hash = res.get("rawPixelHash")
        changed = new_hash != old_hash
        if changed:
            self.pixel_hash = new_hash
            self.image_version_counter += 1
            self.image_version = "r%d" % self.image_version_counter
            step = {"step": len(self.pixel_steps) + 1, "kind": "pixel.set",
                    "x": x, "y": y, "value": value, "previousVersion": old_version,
                    "imageVersion": self.image_version, "previousHash": old_hash,
                    "rawPixelHash": new_hash}
            self.pixel_steps.append(step)
            self._record_history("pixel.set", {"x": x, "y": y, "value": value,
                                               "previousHash": old_hash})
        return ok(imageVersion=self.image_version, pixelHash=self.pixel_hash,
                  previousPixelHash=old_hash, changedRawPixels=changed,
                  display=self.display_state(), rawPixelValue=value)

    # ---------------- calibration ----------------
    def set_calibration(self, pixel_width, pixel_height, unit="um"):
        for val in (pixel_width, pixel_height):
            if isinstance(val, bool) or not isinstance(val, (int, float)) \
                    or not math.isfinite(float(val)) or float(val) <= 0:
                return self._err("validation_failed", "pixel width/height must be positive finite numbers",
                                 reason="invalid_calibration", recoverable=True,
                                 actions=("reload",))
        if not isinstance(unit, str) or not unit:
            return self._err("validation_failed", "calibration unit must be non-empty",
                             reason="invalid_calibration", recoverable=True,
                             actions=("reload",))
        if self.image_engine is None or not callable(getattr(self.image_engine, "set_calibration", None)):
            return self._err("invalid_request", "no image engine attached", reason="no_image_engine")
        res = self.image_engine.set_calibration(self.engine_image_id, pixel_width, pixel_height, unit)
        if not res.get("ok"):
            return res
        cal = _norm_calibration(res.get("calibration"))
        self.calibration = cal
        self._record_history("calibration.set", {"pixelWidth": cal["pixelWidth"],
                                                 "pixelHeight": cal["pixelHeight"],
                                                 "unit": cal["unit"]})
        return ok(calibration=copy.deepcopy(cal),
                  imagejCalibration=copy.deepcopy(res.get("calibration")),
                  rawPixelHash=self.pixel_hash, imageVersion=self.image_version,
                  changedRawPixels=False)

    def reset_calibration(self):
        d = self.profile.get("defaultCalibration") or {}
        return self.set_calibration(d.get("pixelWidth", 1.0), d.get("pixelHeight", 1.0),
                                    d.get("unit", "um"))

    # ---------------- stack metadata capability ----------------
    def set_stack_position(self, frame=0, channel=0):
        if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0
                   for v in (frame, channel)):
            return self._err("invalid_request", "frame/channel must be non-negative integers",
                             reason="invalid_frame_channel")
        if not self.profile.get("supportsFrameChannel") and (frame != 0 or channel != 0):
            return self._err("unsupported_capability",
                             "profile does not support non-zero frame/channel positions",
                             reason="frame_channel_not_supported",
                             details={"profile": self.profile_id, "supportsFrameChannel": False,
                                      "requested": {"frame": frame, "channel": channel}})
        self.frame = frame
        self.channel = channel
        self._record_history("stack.position", {"frame": frame, "channel": channel})
        return ok(frame=self.frame, channel=self.channel, profile=self.profile_id)

    # ---------------- ROI management ----------------
    def _roi_error(self, message, reason, details=None):
        return self._err("validation_failed", message, reason=reason, details=details or {},
                         recoverable=True, actions=("reload",))

    def _validate_rect(self, x, y, width, height):
        if not all(isinstance(v, int) and not isinstance(v, bool)
                   for v in (x, y, width, height)):
            return None, self._err("invalid_request", "ROI x/y/width/height must be integers",
                                   reason="invalid_roi")
        if width <= 0 or height <= 0 or x < 0 or y < 0 \
                or x + width > self.width or y + height > self.height:
            return None, self._roi_error("ROI is outside image bounds", "roi_out_of_bounds",
                                         {"roi": [x, y, width, height],
                                          "image": [self.width, self.height]})
        return [x, y, width, height], None

    def select_roi(self, roi_id, kind="rectangle", x=None, y=None, width=None, height=None,
                   xpoints=None, ypoints=None, name=None):
        if not isinstance(roi_id, str) or not roi_id:
            return self._err("invalid_request", "roi_id must be a non-empty string",
                             reason="invalid_roi_id")
        if roi_id in self.rois:
            return self._err("invalid_command", "ROI id already exists",
                             reason="duplicate_roi", details={"roiId": roi_id})
        if kind in ("rectangle", "rect", "ellipse", "oval"):
            rect, err = self._validate_rect(x, y, width, height)
            if err is not None:
                return err
            canonical_kind = "rectangle" if kind in ("rectangle", "rect") else "ellipse"
            roi = {
                "roiId": roi_id, "name": name or roi_id, "kind": canonical_kind,
                "imageId": self.image_id, "x": x, "y": y, "width": width, "height": height,
                "rect": rect, "bounds": {"x": x, "y": y, "width": width, "height": height},
                "coordinateSystem": copy.deepcopy(COORDINATE_SYSTEM),
            }
        elif kind == "polygon":
            if not isinstance(xpoints, list) or not isinstance(ypoints, list) \
                    or len(xpoints) != len(ypoints) or len(xpoints) < 3:
                return self._err("invalid_request", "polygon ROI requires >=3 matching integer points",
                                 reason="invalid_roi")
            for px, py in zip(xpoints, ypoints):
                if not isinstance(px, int) or isinstance(px, bool) \
                        or not isinstance(py, int) or isinstance(py, bool):
                    return self._err("invalid_request", "polygon coordinates must be integers",
                                     reason="invalid_roi")
                if px < 0 or py < 0 or px >= self.width or py >= self.height:
                    return self._roi_error("polygon point outside image bounds", "roi_out_of_bounds",
                                           {"point": [px, py], "image": [self.width, self.height]})
            xs = [min(xpoints), max(xpoints)]
            ys = [min(ypoints), max(ypoints)]
            bx, by = xs[0], ys[0]
            bw, bh = xs[1] - xs[0] + 1, ys[1] - ys[0] + 1
            roi = {
                "roiId": roi_id, "name": name or roi_id, "kind": "polygon",
                "imageId": self.image_id, "x": bx, "y": by, "width": bw, "height": bh,
                "rect": [bx, by, bw, bh], "xpoints": list(xpoints), "ypoints": list(ypoints),
                "points": [[px, py] for px, py in zip(xpoints, ypoints)],
                "bounds": {"x": bx, "y": by, "width": bw, "height": bh},
                "coordinateSystem": copy.deepcopy(COORDINATE_SYSTEM),
            }
        else:
            return self._err("unsupported_operation", "unsupported ROI kind %r" % (kind,),
                             reason="unsupported_roi_kind", details={"kind": kind},
                             actions=("reselect",))
        self.rois[roi_id] = roi
        self.roi_order.append(roi_id)
        self.active_roi_id = roi_id
        self._record_history("roi.select", {"roiId": roi_id, "kind": roi["kind"],
                                            "bounds": roi["bounds"]})
        return ok(roi=copy.deepcopy(roi), activeRoiId=roi_id, rawPixelHash=self.pixel_hash,
                  imageVersion=self.image_version)

    def get_roi(self, roi_id=None):
        rid = roi_id or self.active_roi_id
        if rid is None or rid not in self.rois:
            return self._err("not_found", "ROI not found", reason="roi_not_found",
                             details={"roiId": rid}, recoverable=True, actions=("reload",))
        return ok(roi=copy.deepcopy(self.rois[rid]), activeRoiId=self.active_roi_id)

    def list_rois(self):
        return ok(rois=[copy.deepcopy(self.rois[rid]) for rid in self.roi_order],
                  activeRoiId=self.active_roi_id)

    def clear_roi(self, roi_id=None):
        rid = roi_id or self.active_roi_id
        if rid is None or rid not in self.rois:
            return self._err("not_found", "ROI not found", reason="roi_not_found",
                             details={"roiId": rid}, recoverable=True, actions=("reload",))
        del self.rois[rid]
        self.roi_order = [x for x in self.roi_order if x != rid]
        self.active_roi_id = self.roi_order[-1] if self.roi_order else None
        self._record_history("roi.clear", {"roiId": rid})
        return ok(clearedRoiId=rid, activeRoiId=self.active_roi_id,
                  remaining=len(self.roi_order))

    # ---------------- measurement ----------------
    def _engine_roi(self, roi):
        if roi["kind"] in ("rectangle", "ellipse"):
            return {"kind": roi["kind"], "x": roi["x"], "y": roi["y"],
                    "width": roi["width"], "height": roi["height"]}
        return {"kind": "polygon", "xpoints": list(roi["xpoints"]),
                "ypoints": list(roi["ypoints"])}

    def measure(self, roi_id=None, label=None):
        if self.image_engine is None or not callable(getattr(self.image_engine, "measure_roi", None)):
            return self._err("invalid_request", "no image engine attached", reason="no_image_engine")
        rid = roi_id or self.active_roi_id
        if rid is None:
            return self._err("invalid_request", "no active ROI to measure", reason="no_active_roi")
        if rid not in self.rois:
            return self._err("not_found", "ROI not found", reason="roi_not_found",
                             details={"roiId": rid}, recoverable=True, actions=("reload",))
        roi = self.rois[rid]
        self.request_counter += 1
        req_id = "%s-req-%04d" % (self.session_id, self.request_counter)
        run_id = "imagej-run-%04d" % self.request_counter
        context = {
            "sessionId": self.session_id,
            "runId": run_id,
            "requestId": req_id,
            "imageVersion": self.image_version,
            "profile": self.profile_id,
            "frame": self.frame,
            "channel": self.channel,
            "coordinateSystem": copy.deepcopy(roi["coordinateSystem"]),
        }
        res = self.image_engine.measure_roi(self.engine_image_id, self._engine_roi(roi), context)
        if not res.get("ok"):
            return res
        if res.get("rawPixelHash") != self.pixel_hash:
            return self._err("validation_failed",
                             "ImageJ measurement raw pixel hash does not match current image",
                             reason="raw_pixel_hash_changed",
                             details={"expected": self.pixel_hash,
                                      "actual": res.get("rawPixelHash")},
                             recoverable=True, actions=("reload",))
        values = copy.deepcopy(res.get("values") or {})
        self.result_counter += 1
        row_id = "row-%04d" % self.result_counter
        unit = self.calibration["unit"]
        row = {
            "rowId": row_id,
            "sequence": self.result_counter,
            "label": label or ("%s#%d" % (rid, self.result_counter)),
            "imageId": self.image_id,
            "imageFile": self.display_name,
            "imageVersion": self.image_version,
            "profile": self.profile_id,
            "roiId": rid,
            "roiKind": roi["kind"],
            "roi": copy.deepcopy(roi),
            "rect": copy.deepcopy(roi["rect"]),
            "x": roi["x"], "y": roi["y"], "width": roi["width"], "height": roi["height"],
            "coordinateSystem": copy.deepcopy(roi["coordinateSystem"]),
            "frame": self.frame, "channel": self.channel,
            "calibration": copy.deepcopy(self.calibration),
            "unitLabel": self.calibration["unitLabel"],
            "areaUnit": (unit + "^2"),
            "method": res.get("method"),
            "runId": res.get("runId"),
            "requestId": res.get("requestId"),
            "engine": copy.deepcopy(res.get("engine")),
            "inputDigest": res.get("inputDigest"),
            "paramsDigest": res.get("paramsDigest"),
            "rawPixelHash": self.pixel_hash,
            "imagejVersion": res.get("imagejVersion"),
            "values": copy.deepcopy(values),
            "resultsTable": copy.deepcopy(res.get("resultsTable")),
            "resultsTableColumns": copy.deepcopy(res.get("resultsTableColumns")),
            "resultsTableRowString": res.get("resultsTableRowString"),
            "areaPx": values.get("areaPx"),
            "areaUm2": values.get("areaUm2"),
            "mean": values.get("mean"),
            "stdDev": values.get("stdDev"),
            "min": values.get("min"),
            "max": values.get("max"),
            "intDen": values.get("intDen"),
            "rawIntDen": values.get("rawIntDen"),
            "integratedDensity": values.get("integratedDensity"),
            "sum": values.get("sum"),
            "centroid": copy.deepcopy(values.get("centroid")),
            "roiCenter": copy.deepcopy(values.get("roiCenter")),
        }
        self.results.append(row)
        self._record_history("measure", {"rowId": row_id, "roiId": rid,
                                         "areaPx": row["areaPx"], "areaUm2": row["areaUm2"],
                                         "mean": row["mean"]})
        return ok(row=copy.deepcopy(row), result=copy.deepcopy(res),
                  rowId=row_id, count=len(self.results))

    def results_public(self):
        return copy.deepcopy(self.results)

    def result_table(self):
        return {
            "schema": "image.results.v1",
            "columns": list(RESULT_COLUMNS),
            "rowCount": len(self.results),
            "rows": copy.deepcopy(self.results),
        }

    def locate_result(self, row_id):
        row = next((r for r in self.results if r.get("rowId") == row_id), None)
        if row is None:
            return self._err("not_found", "result row not found", reason="result_not_found",
                             details={"rowId": row_id}, recoverable=True,
                             actions=("reload",))
        stale = self.image_version != row["imageVersion"]
        return ok(
            rowId=row_id, imageId=row["imageId"], imageFile=row["imageFile"],
            imageVersion=row["imageVersion"], profile=row["profile"],
            roiId=row["roiId"], roi=copy.deepcopy(row["roi"]),
            rect=copy.deepcopy(row["rect"]), x=row["x"], y=row["y"],
            width=row["width"], height=row["height"],
            coordinateSystem=copy.deepcopy(row["coordinateSystem"]),
            frame=row["frame"], channel=row["channel"],
            calibration=copy.deepcopy(row["calibration"]),
            currentImageId=self.image_id, currentImageVersion=self.image_version,
            available=not stale, stale=stale,
            values=copy.deepcopy(row["values"]),
            row=copy.deepcopy(row),
        )

    # ---------------- threshold / particles (explicit ImageJ ops) ----------------
    def threshold(self, low, high):
        if self.image_engine is None or not callable(getattr(self.image_engine, "threshold", None)):
            return self._err("invalid_request", "no image engine attached", reason="no_image_engine")
        res = self.image_engine.threshold(self.engine_image_id, low, high)
        if not res.get("ok"):
            return res
        self._record_history("threshold", {"low": low, "high": high,
                                           "insideCount": (res.get("threshold") or {}).get("insideCount")})
        return ok(threshold=copy.deepcopy(res.get("threshold")),
                  rawPixelHash=self.pixel_hash, imageVersion=self.image_version)

    def particle_analysis(self, low, high, min_size=0.0, max_size=None):
        if self.image_engine is None or not callable(getattr(self.image_engine, "particle_analysis", None)):
            return self._err("invalid_request", "no image engine attached", reason="no_image_engine")
        res = self.image_engine.particle_analysis(self.engine_image_id, low, high,
                                                  min_size=min_size, max_size=max_size)
        if not res.get("ok"):
            return res
        p = res.get("particles") or {}
        self._record_history("particle_analysis", {"low": low, "high": high,
                                                    "particleCount": p.get("particleCount")})
        return ok(particles=copy.deepcopy(p), rawPixelHash=self.pixel_hash,
                  imageVersion=self.image_version)

    def close_image(self):
        if self.image_engine is not None and callable(getattr(self.image_engine, "close_image", None)):
            res = self.image_engine.close_image(self.engine_image_id)
            if not res.get("ok"):
                return res
            return ok(imageId=self.image_id, closed=True)
        return ok(imageId=self.image_id, closed=False)


__all__ = ["COORDINATE_SYSTEM", "ImageSession", "ImageSessionError", "METHOD",
           "RESULT_COLUMNS", "SESSION_SCHEMA"]
