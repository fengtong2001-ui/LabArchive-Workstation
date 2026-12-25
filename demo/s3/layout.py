"""Linked scientific vector layout board used by DEMO-03 S3/S4 (MOD-K public API).

Composes editors.vector.VectorSession and adapters.vector_render without
reimplementing vector layout logic.  Two independent linked data frames (panel
A/B) sit on one artboard across two layers, plus a second artboard and title
shape; data refresh updates only the target frame's content/binding while the
other frame, panel labels, outer geometry, layer/artboard order and secondary
documents stay unchanged.
"""
from __future__ import annotations

import copy

from adapters.vector_render import render_document, render_svg
from editors.vector import VectorSession

DEFAULT_FRAME_A_DATA = {"kind": "bars", "categories": ["ctrl", "treat"],
                        "values": [2.0, 4.0]}
DEFAULT_FRAME_B_DATA = {"kind": "points", "points": [[0, 0], [1, 2], [2, 1],
                                                     [3, 2], [4, 0]]}
DEFAULT_SOURCE_A = "figure-A"
DEFAULT_SOURCE_B = "figure-B"


class LinkedLayoutBoard:
    def __init__(self, session_id="layout-board", recalc_port=None,
                 source_a=DEFAULT_SOURCE_A, source_b=DEFAULT_SOURCE_B,
                 frame_a_data=None, frame_b_data=None, snapshot=None):
        if snapshot is not None:
            self.vector = VectorSession.from_snapshot(
                copy.deepcopy(snapshot),
                session_id=session_id if session_id is not None
                else snapshot.get("sessionId"),
                recalc_port=recalc_port)
            frames = sorted(
                [o for o in self.vector.objects.values() if o.get("kind") == "dataFrame"],
                key=lambda o: o["objectId"])
            if len(frames) != 2:
                raise ValueError("layout snapshot must contain two linked frames")
            self.frame_a_id = frames[0]["objectId"]
            self.frame_b_id = frames[1]["objectId"]
            return
        data_a = copy.deepcopy(DEFAULT_FRAME_A_DATA if frame_a_data is None
                               else frame_a_data)
        data_b = copy.deepcopy(DEFAULT_FRAME_B_DATA if frame_b_data is None
                               else frame_b_data)
        self.vector = VectorSession(session_id=session_id, recalc_port=recalc_port)
        r_title = self.vector.add_shape(
            "artboard-0001", "layer-0001", shape_type="rect",
            x=40, y=16, width=720, height=28, name="Title band",
            style={"fill": "#EEF2F7", "stroke": "#8899AA", "strokeWidth": 1})
        assert r_title.get("ok"), r_title
        r_layer = self.vector.add_layer("artboard-0001", "Panels Right")
        assert r_layer.get("ok"), r_layer
        r_a = self.vector.add_data_frame(
            "artboard-0001", "layer-0001", source_a, 1, data_a, panel_label="A",
            x=40, y=70, width=320, height=240, name="Panel A frame",
            style={"fill": "#FFFFFF", "stroke": "#222222", "strokeWidth": 1})
        assert r_a.get("ok"), r_a
        layer_right = r_layer["layer"]["layerId"]
        r_b = self.vector.add_data_frame(
            "artboard-0001", layer_right, source_b, 1, data_b, panel_label="B",
            x=420, y=70, width=320, height=240, name="Panel B frame",
            style={"fill": "#FFFFFF", "stroke": "#111111", "strokeWidth": 1.5})
        assert r_b.get("ok"), r_b
        r_board2 = self.vector.add_artboard("Appendix", 600, 400, x=900, y=20)
        assert r_board2.get("ok"), r_board2
        r_legend = self.vector.add_shape(
            "artboard-0002", r_board2["layer"]["layerId"], shape_type="rect",
            x=20, y=20, width=200, height=40, name="Appendix legend",
            style={"fill": "#F7F9FC", "stroke": "#556677", "strokeWidth": 1})
        assert r_legend.get("ok"), r_legend
        self.frame_a_id = r_a["objectId"]
        self.frame_b_id = r_b["objectId"]

    @classmethod
    def from_snapshot(cls, snapshot, recalc_port=None, session_id=None):
        return cls(snapshot=snapshot, recalc_port=recalc_port, session_id=session_id)

    def snapshot(self):
        return self.vector.to_snapshot()

    def binding_a(self):
        return self.vector.get_frame_binding(self.frame_a_id)

    def binding_b(self):
        return self.vector.get_frame_binding(self.frame_b_id)

    def update_frame_a(self, source_version, data, source_id=None):
        return self.vector.update_frame_data(self.frame_a_id, source_version,
                                             data, source_id=source_id)

    def update_frame_b(self, source_version, data, source_id=None):
        return self.vector.update_frame_data(self.frame_b_id, source_version,
                                             data, source_id=source_id)

    def render_artboard(self, artboard_id="artboard-0001", format="svg",
                        options=None):
        return render_svg(self.vector.to_snapshot(), artboard_id=artboard_id,
                          format=format, options=options)

    def render_document(self, format="svg", options=None):
        return render_document(self.vector.to_snapshot(), format=format,
                               options=options)

    def layout_info(self):
        artboard = self.vector.get_artboard("artboard-0001")["artboard"]
        objects = self.vector.list_objects()["objects"]
        return {
            "artboardOrder": list(self.vector.artboard_order),
            "artboard1": copy.deepcopy(artboard),
            "paintOrder": [o["objectId"] for o in objects],
            "frameA": copy.deepcopy(self.vector.get_object(self.frame_a_id)["object"]),
            "frameB": copy.deepcopy(self.vector.get_object(self.frame_b_id)["object"]),
            "frameBindings": {
                "A": self.binding_a(),
                "B": self.binding_b(),
            },
            "probeCalls": list(self.vector.recalc_port.calls)
            if self.vector.recalc_port is not None
            and hasattr(self.vector.recalc_port, "calls") else [],
            "frameDataUpdateCount": self.vector.frame_data_update_count,
        }

    def make_second_document(self, offset_x=0.0, offset_y=300.0,
                             session_id="layout-secondary", recalc_port=None):
        """Create an independent document with the same source/version/content
        but different page coordinates (no shared layout state)."""
        primary = self.vector
        fa = copy.deepcopy(primary.get_object(self.frame_a_id)["object"])
        fb = copy.deepcopy(primary.get_object(self.frame_b_id)["object"])
        vec = VectorSession(session_id=session_id, recalc_port=recalc_port)
        assert vec.add_shape(
            "artboard-0001", "layer-0001", shape_type="rect",
            x=40, y=16, width=720, height=28, name="Title band",
            style={"fill": "#EEF2F7", "stroke": "#8899AA", "strokeWidth": 1}).get("ok")
        lr = vec.add_layer("artboard-0001", "Panels Right")
        assert lr.get("ok")
        ra = vec.add_data_frame(
            "artboard-0001", "layer-0001", fa["binding"]["sourceId"],
            fa["binding"]["sourceVersion"], copy.deepcopy(fa["content"]),
            panel_label=fa["panelLabel"], x=fa["x"] + offset_x,
            y=fa["y"] + offset_y, width=fa["width"], height=fa["height"],
            name=fa["name"], style=copy.deepcopy(fa["style"]),
            locked=fa["locked"], visible=fa["visible"])
        assert ra.get("ok"), ra
        rb = vec.add_data_frame(
            "artboard-0001", lr["layer"]["layerId"], fb["binding"]["sourceId"],
            fb["binding"]["sourceVersion"], copy.deepcopy(fb["content"]),
            panel_label=fb["panelLabel"], x=fb["x"] + offset_x,
            y=fb["y"] + offset_y, width=fb["width"], height=fb["height"],
            name=fb["name"], style=copy.deepcopy(fb["style"]),
            locked=fb["locked"], visible=fb["visible"])
        assert rb.get("ok"), rb
        r2 = vec.add_artboard("Appendix", 600, 400, x=900, y=20)
        assert r2.get("ok")
        assert vec.add_shape(
            "artboard-0002", r2["layer"]["layerId"], shape_type="rect",
            x=20, y=20, width=200, height=40, name="Appendix legend",
            style={"fill": "#F7F9FC", "stroke": "#556677", "strokeWidth": 1}).get("ok")
        return LinkedLayoutBoard(
            session_id=session_id, recalc_port=recalc_port,
            snapshot=vec.to_snapshot())
