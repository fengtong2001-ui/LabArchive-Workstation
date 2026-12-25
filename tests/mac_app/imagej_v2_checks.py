"""Synthetic, headless ImageJ1 checks with an independent Java oracle."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest.mock import patch



import runtime.imagej_v2.client as ij
from runtime.wb_box_quant import measure_centers, rotate_native_bilinear, write_native_gray_png

ORACLE = """
import ij.*;
import ij.io.Opener;
import ij.measure.Measurements;
import ij.process.*;
import ij.gui.ProfilePlot;
class Oracle {
    public static void main(String[] args) {
        ImagePlus im = new Opener().openImage(args[0]);
        im.setRoi(12,8,8,8);
        ImageStatistics s = im.getStatistics(Measurements.MEAN | Measurements.AREA);
        System.out.println(s.mean*s.pixelCount);
        System.out.println(new ProfilePlot(im).getProfile()[3]);
        im.deleteRoi();
        ImageProcessor ip = im.getProcessor();
        ip.setInterpolationMethod(ImageProcessor.BILINEAR);
        ip.rotate(0.5);
        System.out.println(ip.get(12,8));
    }
}
"""


def verify():
    from run_tests import APP, BRIDGE, RPCClient, create_env, child_imagej_pids, process_alive
    resources = APP/"Contents/Resources"
    bundle = resources/"ImageJ"
    assert (bundle/"helper-v2/ImageJHelperV2.class").is_file()
    assert (bundle/"ij-1.54p.jar").read_bytes() == (ij.IJ/"ij-1.54p.jar").read_bytes()
    assert not list(APP.rglob("javac")) and not list(APP.rglob("jdk-21"))
    assert (bundle/"jre-21/Contents/Home/bin/java").is_file()
    assert ij.call("version") == "1.54p"
    first = ij._process
    first.kill()
    first.wait()
    assert ij.call("version") == "1.54p" and ij._process is not first
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        c = RPCClient(BRIDGE,root,create_env(resources,root/"presets.json"),os.devnull)
        pids = []
        try:
            project = Path(c.call("project.create_demo",dict(parent=tmp))["projectPath"])
            path = project/"images/oracle.png"
            px = [58000]*(32*64)
            for y in range(8,16):
                px[y*64+12:y*64+20] = [10001]*8
                px[y*64+40:y*64+48] = [10129]*8
            write_native_gray_png(path,64,32,px,16)
            original = path.read_bytes()
            src = root/"Oracle.java"
            src.write_text(ORACLE)
            javac_bin = None
            for cand in (
                os.environ.get("LABARCHIVE_JAVAC"),
                str(ij.IJ/"jdk-21/Contents/Home/bin/javac"),
                os.path.expanduser("~/Library/Application Support/craft-anything/engines/jdk/Home/bin/javac"),
                shutil.which("javac"),
            ):
                if cand and Path(cand).is_file():
                    chk = subprocess.run([cand, "-version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    if chk.returncode == 0:
                        javac_bin = cand
                        break
            assert javac_bin, "No working JDK 21 javac found"
            subprocess.run([javac_bin,"--release","21","-cp",
                            bundle/"ij-1.54p.jar",src],check=True)
            values = subprocess.check_output([bundle/"jre-21/Contents/Home/bin/java","-Djava.awt.headless=true",
                "-cp",str(root)+":"+str(bundle/"ij-1.54p.jar"),"Oracle",path],text=True)
            total,profile,rot = map(float,values.splitlines())
            with patch.object(ij,"call",wraps=ij.call) as calls:
                rows = measure_centers(64,32,px,[(16,12),(44,12)],8,8,"dark_bands",3,"ring_mean",65535)
                assert calls.call_count == 1
            assert rows[0]["boxRawSum"] == total and rows[0]["netIntDen"]-rows[1]["netIntDen"] == 8192
            roi = dict(x=12,y=8,width=8,height=8)
            assert ij.plane("profile",64,32,px,16,roi=roi,axis="x")[3] == profile
            assert len(ij.plane("profile",64,32,px,16,roi=roi,axis="x",radius=3)) == 8
            for depth in (8,16):
                threshold = ij.plane("limit",4,4,[20,20,200,200]*4,depth,low=None,high=(1<<depth)-1)
                assert threshold["insideCount"] == 8 and threshold["insideMean"] == 200
            w,h,r = rotate_native_bilinear(64,32,px,16,.5)
            assert r[(8+(h-32)//2)*w+12+(w-64)//2] == rot
            c.call("image.open",dict(path="images/oracle.png"))
            c.call("image.roi",roi)
            assert c.call("image.measure")["measurement"]["intDen"] == total
            hashes = []
            for angle in (.5,1,-.5,.5,0):
                out = c.call("image.set_display",dict(rotationDeg=angle))
                assert out["summary"]["bitDepth"] == 16
                hashes.append(out["previewRawPixelHash"])
            assert len(set(hashes[:3])) == 3 and hashes[0] == hashes[3]
            c.call("image.roi",roi)
            assert c.call("image.measure")["measurement"]["mean"] == 10001
            assert path.read_bytes() == original
            profile_result = c.call("image.profile", dict(smoothing=1,axis="x"))
            assert profile_result["bitDepth"] == 16 and profile_result["peakCount"] == 2
            measured = c.call("image.measure_batch",dict(profileId=profile_result["profileId"]))
            assert len(measured["imageJStatistics"]) == measured["count"] == 2
            assert measured["engineProvenance"]["parameters"]["imageJ"] == "1.54p"
            pids = child_imagej_pids(c.proc.pid)
            assert pids
        finally:
            c.close()
            proc = ij._process
            ij.close()
        assert proc.poll() is not None and not any(map(process_alive,pids))
    return dict(result="PASS", version="1.54p", restart=True, survivingHelpers=0,
                autoThresholdDepths=[8,16], batchRPCs=1, sourceUnchanged=True, oracleIntDen=total, oracleProfile=profile,
                oracleRotatedPixel=rot, nativeDepth=16, repeatRotation=True, jdkPackaged=False)


if __name__ == "__main__":
    print(json.dumps(verify(),indent=2))
