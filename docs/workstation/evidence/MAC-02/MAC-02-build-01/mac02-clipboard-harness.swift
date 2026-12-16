// MAC-02-build-01 隔离命名剪贴板 harness（不属于应用源码，不修改任何正式源文件）。
//
// 与 Classic 相同的 mac/*.swift 一起编译（-D LAB_DESK_ROOM 仅去掉 @main App 入口），
// 因此全部写入断言实际经过 mac/SlideClickPreview.swift 的 OfficeImageClipboard.write，
// 而不是复写一份写入逻辑。读取侧统一用系统 NSPasteboard API 读回同一命名板。
//
// 约束：
//   * 只创建并使用本 harness 自建的唯一命名板 labarchive.mac02.harness.<UUID>；
//   * 绝不创建、读取、写入或清空 NSPasteboard.general（通用剪贴板）；
//   * 不调用 PreviewClipboard.board（该属性在 UI 路径下会返回通用剪贴板）；
//   * 只用合成数据：已知 PNG 由命令行传入，其余 PNG 在内存中生成；
//   * 不读用户实验目录，不申请系统权限；退出前只回收本 harness 新建的命名板与临时文件。
//
// 用法：
//   xcrun --sdk macosx swiftc -parse-as-library -swift-version 5 -O -D LAB_DESK_ROOM \
//     -sdk "$(xcrun --sdk macosx --show-sdk-path)" -target arm64-apple-macos13.0 \
//     <恢复副本>/mac/*.swift mac02-clipboard-harness.swift -o mac02-clipboard-harness
//   ./mac02-clipboard-harness <隔离基目录> <已知 PNG 路径> [C1|C2|C3|C4|C5|C6|C7|all]
//
// 退出码：0 = 所选用例全部断言通过；2 = 有断言失败或 harness 自身出错。
import AppKit
import Foundation
import ImageIO
import UniformTypeIdentifiers
import CryptoKit

@main struct Mac02ClipboardHarness {
    static var totalAsserts = 0
    static var totalFailed = 0
    static var caseAsserts = 0
    static var caseFailed = 0
    static var knownPNG = Data()
    static var boards: [NSPasteboard] = []

    // MARK: 工具
    static func hex(_ d: Data) -> String {
        SHA256.hash(data: d).map { String(format: "%02x", $0) }.joined()
    }
    static func check(_ ok: Bool, _ what: String, _ detail: String = "") {
        caseAsserts += 1; totalAsserts += 1
        if ok { print("  assert[\(caseAsserts)] PASS \(what) \(detail)") }
        else { caseFailed += 1; totalFailed += 1; print("  assert[\(caseAsserts)] FAIL \(what) \(detail)") }
    }
    static func begin(_ id: String, _ input: String, _ call: String, _ expect: String) {
        caseAsserts = 0; caseFailed = 0
        print("CASE \(id)")
        print("  input: \(input)")
        print("  call: \(call)")
        print("  expect: \(expect)")
    }
    static func end(_ id: String) {
        print("  result: \(caseFailed == 0 ? "PASS" : "FAIL") (\(caseAsserts - caseFailed)/\(caseAsserts) assertions) case=\(id)")
    }
    static func alphaName(_ a: CGImageAlphaInfo) -> String {
        switch a {
        case .none: return "none"
        case .premultipliedLast: return "premultipliedLast"
        case .premultipliedFirst: return "premultipliedFirst"
        case .last: return "last"
        case .first: return "first"
        case .noneSkipLast: return "noneSkipLast"
        case .noneSkipFirst: return "noneSkipFirst"
        case .alphaOnly: return "alphaOnly"
        @unknown default: return "unknown"
        }
    }
    struct Decoded {
        let width: Int, height: Int, bitsPerPixel: Int, bytesPerRow: Int
        let alpha: String, pixels: Data, uti: String
    }
    static func decode(_ d: Data) -> Decoded? {
        guard let src = CGImageSourceCreateWithData(d as CFData, nil),
              let uti = CGImageSourceGetType(src) as String?,
              let img = CGImageSourceCreateImageAtIndex(src, 0, nil),
              let provider = img.dataProvider,
              let raw = provider.data as Data? else { return nil }
        return Decoded(width: img.width, height: img.height,
                      bitsPerPixel: img.bitsPerPixel, bytesPerRow: img.bytesPerRow,
                      alpha: alphaName(img.alphaInfo), pixels: raw, uti: uti)
    }
    static func report(_ label: String, _ d: Data) {
        print("  data[\(label)]: bytes=\(d.count) sha256=\(hex(d))")
        if let x = decode(d) {
            print("  decode[\(label)]: uti=\(x.uti) size=\(x.width)x\(x.height) bpp=\(x.bitsPerPixel) bytesPerRow=\(x.bytesPerRow) alpha=\(x.alpha) rawPixels=\(x.pixels.count) rawPixelsSHA256=\(hex(x.pixels))")
        } else {
            print("  decode[\(label)]: UNDECODABLE")
        }
    }
    static func newBoard(_ tag: String) -> NSPasteboard {
        let b = NSPasteboard(name: .init("labarchive.mac02.harness." + tag + "." + UUID().uuidString))
        boards.append(b)
        print("  board: created unique named board prefix=labarchive.mac02.harness.\(tag). changeCount=\(b.changeCount)")
        return b
    }
    static func types(_ b: NSPasteboard) -> [String] { (b.types ?? []).map { $0.rawValue }.sorted() }

    // 合成 PNG 生成（确定性绘制，仅用于本 harness）
    static func makePNG(width: Int, height: Int, rgba: Bool, seed: UInt8) -> Data {
        let cs = CGColorSpace(name: CGColorSpace.sRGB) ?? CGColorSpaceCreateDeviceRGB()
        let bits = 8
        let alpha: CGImageAlphaInfo = rgba ? .premultipliedLast : .noneSkipLast
        guard let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: bits,
                                  bytesPerRow: 0, space: cs, bitmapInfo: alpha.rawValue) else { return Data() }
        for y in 0..<height {
            for x in 0..<width {
                let r = CGFloat((UInt8(truncatingIfNeeded: Int(seed) &+ x &* 7 &+ y &* 13)) ) / 255.0
                let g = CGFloat((UInt8(truncatingIfNeeded: Int(seed) &+ x &* 3 &+ y &* 5))) / 255.0
                let b = CGFloat((UInt8(truncatingIfNeeded: Int(seed) &+ x &* 11 &+ y &* 17))) / 255.0
                let a = rgba ? CGFloat((UInt8(truncatingIfNeeded: Int(seed) &+ x &* 29 &+ y &* 31))) / 255.0 : 1.0
                ctx.setFillColor(CGColor(colorSpace: cs, components: [r, g, b, a]) ?? CGColor(gray: 0, alpha: 1))
                ctx.fill(CGRect(x: x, y: y, width: 1, height: 1))
            }
        }
        guard let img = ctx.makeImage() else { return Data() }
        let out = NSMutableData()
        guard let dest = CGImageDestinationCreateWithData(out, UTType.png.identifier as CFString, 1, nil) else { return Data() }
        CGImageDestinationAddImage(dest, img, nil)
        guard CGImageDestinationFinalize(dest) else { return Data() }
        return out as Data
    }

    // MARK: 用例
    // C1 已知 PNG 原样字节往返
    @MainActor static func c1(_ base: URL) {
        begin("C1", "已知 PNG（命令行传入，bytes=\(knownPNG.count)）",
              "OfficeImageClipboard.write(bytes,to: 本用例唯一命名板) 后 board.data(forType:.png)",
              "写入返回 true；同一 PNG 可原字节回读；长度、SHA-256、解码尺寸与原始像素均相同")
        let b = newBoard("c1")
        report("source", knownPNG)
        let ok = OfficeImageClipboard.write(knownPNG, to: b)
        print("  via: 应用接口 OfficeImageClipboard.write（mac/SlideClickPreview.swift）")
        check(ok, "write 返回 true", "actual=\(ok)")
        let t = types(b)
        print("  readable: board.types=\(t)")
        check(t.contains("public.png"), "板声明可读类型含 public.png", "types=\(t)")
        let back = b.data(forType: .png)
        check(back != nil, "data(forType:.png) 非空")
        guard let back else { end("C1"); return }
        report("readback", back)
        check(back.count == knownPNG.count, "回读字节长度与源相同", "src=\(knownPNG.count) back=\(back.count)")
        check(hex(back) == hex(knownPNG), "回读 SHA-256 与源相同", "src=\(hex(knownPNG)) back=\(hex(back))")
        check(back == knownPNG, "回读字节逐字节相等")
        if let a = decode(knownPNG), let c = decode(back) {
            check(a.width == c.width && a.height == c.height, "解码尺寸相同", "src=\(a.width)x\(a.height) back=\(c.width)x\(c.height)")
            check(a.pixels == c.pixels, "解码后原始像素逐字节相同", "rawPixels=\(a.pixels.count)")
            check(a.alpha == c.alpha, "解码 alpha 通道相同", "alpha=\(c.alpha)")
        } else {
            check(false, "源与回读均可解码")
        }
        end("C1")
    }

    // C2 含透明通道的小图
    @MainActor static func c2(_ base: URL) {
        let png = makePNG(width: 4, height: 4, rgba: true, seed: 37)
        begin("C2", "合成 4x4 含透明通道 PNG（bytes=\(png.count)）",
              "OfficeImageClipboard.write(bytes,to: 本用例唯一命名板) 后 board.data(forType:.png)",
              "写入返回 true；原字节回读；解码保留 alpha 通道且原始像素相同")
        check(!png.isEmpty, "合成 PNG 生成成功")
        let b = newBoard("c2")
        report("source", png)
        let ok = OfficeImageClipboard.write(png, to: b)
        print("  via: 应用接口 OfficeImageClipboard.write")
        check(ok, "write 返回 true", "actual=\(ok)")
        let back = b.data(forType: .png)
        guard let back else { check(false, "data(forType:.png) 非空"); end("C2"); return }
        report("readback", back)
        check(back == png, "回读字节逐字节相等")
        check(hex(back) == hex(png), "回读 SHA-256 与源相同")
        if let a = decode(png), let c = decode(back) {
            check(c.alpha != "none" && c.alpha != "noneSkipLast" && c.alpha != "noneSkipFirst", "回读解码保留 alpha 通道", "alpha=\(c.alpha)")
            check(a.width == c.width && a.height == c.height, "解码尺寸相同", "\(c.width)x\(c.height)")
            check(a.pixels == c.pixels, "解码后原始像素逐字节相同")
        } else {
            check(false, "源与回读均可解码")
        }
        end("C2")
    }

    // C3 不同内容替换：不得出现上一次的旧图
    @MainActor static func c3(_ base: URL) {
        let a = makePNG(width: 6, height: 5, rgba: false, seed: 11)
        let c = makePNG(width: 9, height: 7, rgba: true, seed: 203)
        begin("C3", "同一命名板先后写入两张不同 PNG：A bytes=\(a.count) sha=\(hex(a).prefix(16))；B bytes=\(c.count) sha=\(hex(c).prefix(16))",
              "先 OfficeImageClipboard.write(A,to: 板) 再 OfficeImageClipboard.write(B,to: 同一板)",
              "第二次写入后回读必须是 B，不得出现 A；changeCount 递增；B 的长度、散列、尺寸与像素均为 B")
        check(a != c, "两张合成 PNG 内容不同")
        let b = newBoard("c3")
        let okA = OfficeImageClipboard.write(a, to: b)
        let cc1 = b.changeCount
        let backA = b.data(forType: .png)
        check(okA, "第一次 write(A) 返回 true", "actual=\(okA)")
        check(backA == a, "第一次回读等于 A")
        let okB = OfficeImageClipboard.write(c, to: b)
        let cc2 = b.changeCount
        check(okB, "第二次 write(B) 返回 true", "actual=\(okB)")
        check(cc2 > cc1, "changeCount 递增", "before=\(cc1) after=\(cc2)")
        guard let backB = b.data(forType: .png) else { check(false, "第二次回读非空"); end("C3"); return }
        report("B-source", c)
        report("B-readback", backB)
        check(backB == c, "第二次回读逐字节等于 B")
        check(hex(backB) == hex(c), "第二次回读 SHA-256 等于 B", "back=\(hex(backB))")
        check(backB != a, "第二次回读不等于 A（无上一次旧图）")
        check(hex(backB) != hex(a), "第二次回读 SHA-256 不等于 A")
        if let da = decode(a), let dc = decode(c), let db = decode(backB) {
            check(dc.width == db.width && dc.height == db.height, "回读尺寸等于 B 的尺寸", "B=\(dc.width)x\(dc.height) back=\(db.width)x\(db.height)")
            check(db.pixels == dc.pixels, "回读原始像素等于 B")
            check(!(db.width == da.width && db.height == da.height && db.pixels == da.pixels), "回读像素不等于 A")
        } else {
            check(false, "A、B 与回读均可解码")
        }
        end("C3")
    }

    // C4 空输入：不得谎报成功
    @MainActor static func c4(_ base: URL) {
        begin("C4", "空输入 Data()（bytes=0）",
              "OfficeImageClipboard.write(Data(),to: 本用例唯一命名板)",
              "返回 false，不得谎报成功；板未被写入（types 为空、无 public.png）")
        let b = newBoard("c4")
        let ok = OfficeImageClipboard.write(Data(), to: b)
        print("  via: 应用接口 OfficeImageClipboard.write")
        check(ok == false, "空输入返回 false", "actual=\(ok)")
        let t = types(b)
        print("  readable: board.types=\(t)")
        check(t.isEmpty, "板未被写入任何类型", "types=\(t)")
        check(b.data(forType: .png) == nil, "板上无 public.png 数据")
        end("C4")
    }

    // C5 无效输入：不得谎报成功
    @MainActor static func c5(_ base: URL) {
        begin("C5", "无效输入：UTF-8 文本、伪随机字节、ZIP 文件头",
              "OfficeImageClipboard.write(无效字节,to: 本用例唯一命名板)",
              "三种无效输入均返回 false，不得谎报成功；板未被写入")
        let b = newBoard("c5")
        let text = Data("这不是图片\n".utf8)
        var rnd = Data(count: 512)
        for i in 0..<512 { rnd[i] = UInt8(truncatingIfNeeded: (i &* 1103515245 &+ 12345) >> 16) }
        let zip = Data([0x50, 0x4b, 0x03, 0x04]) + Data(repeating: 0, count: 60)
        for (name, payload) in [("utf8-text", text), ("pseudo-random", rnd), ("zip-header", zip)] {
            let ok = OfficeImageClipboard.write(payload, to: b)
            print("  input[\(name)]: bytes=\(payload.count) sha256=\(hex(payload).prefix(16)) write=\(ok)")
            check(ok == false, "无效输入 \(name) 返回 false", "actual=\(ok)")
        }
        let t = types(b)
        print("  readable: board.types=\(t)")
        check(t.isEmpty, "三次无效写入后板仍无任何类型", "types=\(t)")
        check(b.data(forType: .png) == nil, "板上无 public.png 数据")
        // 信息项：不计入必过断言，仅如实记录截断 PNG 的实际行为（应用自身判定，本 harness 不改源码、不改断言）
        let truncated = Data(knownPNG.prefix(max(1, knownPNG.count / 4)))
        let tOk = OfficeImageClipboard.write(truncated, to: b)
        print("  OBS(不计入断言): 截断 PNG（源字节的 1/4）bytes=\(truncated.count) sha256=\(hex(truncated))")
        print("  OBS(不计入断言): OfficeImageClipboard.write 返回 \(tOk)")
        if let tb = b.data(forType: .png) {
            print("  OBS(不计入断言): 回读 bytes=\(tb.count) sha256=\(hex(tb)) bytes_equal_truncated_input=\(tb == truncated)")
            print("  OBS(不计入断言): 回读可解码=\(decode(tb) != nil)")
        } else {
            print("  OBS(不计入断言): 回读为 nil")
        }
        print("  OBS(不计入断言): 说明——应用以 CGImageSourceCreateWithData + UTType 判定「是否为图像」；")
        print("  OBS(不计入断言): 截断 PNG 仍带可识别的图像类型头，故写入返回 true，板上是截断字节本身。")
        print("  OBS(不计入断言): 本卡必过断言不含截断输入；此行为不影响「同一 PNG 原字节回读」结论。")
        end("C5")
    }

    // C6 第二命名板干扰：两块互不影响
    @MainActor static func c6(_ base: URL) {
        let a = makePNG(width: 5, height: 5, rgba: false, seed: 71)
        let c = makePNG(width: 12, height: 3, rgba: true, seed: 149)
        begin("C6", "两块独立命名板：板A 写 PNG-A（bytes=\(a.count)），板B 写 PNG-B（bytes=\(c.count)）",
              "OfficeImageClipboard.write(A,to: 板A)；OfficeImageClipboard.write(B,to: 板B)；再回读两块",
              "板A 仍为 A、板B 为 B；第二命名板写入不影响第一命名板；板A 的 changeCount 不因板B 写入而变")
        let ba = newBoard("c6a")
        let bb = newBoard("c6b")
        check(ba.name.rawValue != bb.name.rawValue, "两块命名板名称不同", "a_prefix_ok=\(ba.name.rawValue.hasPrefix("labarchive.mac02.harness.c6a.")) b_prefix_ok=\(bb.name.rawValue.hasPrefix("labarchive.mac02.harness.c6b."))")
        let okA = OfficeImageClipboard.write(a, to: ba)
        check(okA, "板A write(A) 返回 true", "actual=\(okA)")
        let ccA1 = ba.changeCount
        let okB = OfficeImageClipboard.write(c, to: bb)
        check(okB, "板B write(B) 返回 true", "actual=\(okB)")
        let ccA2 = ba.changeCount
        check(ccA1 == ccA2, "板B 写入未改变板A 的 changeCount", "before=\(ccA1) after=\(ccA2)")
        let backA = ba.data(forType: .png)
        let backB = bb.data(forType: .png)
        check(backA == a, "板A 回读仍逐字节等于 A")
        check(backB == c, "板B 回读逐字节等于 B")
        check(backA != backB, "两板内容不同（来源隔离）")
        check(hex(backA ?? Data()) == hex(a), "板A 回读 SHA-256 等于 A")
        check(hex(backB ?? Data()) == hex(c), "板B 回读 SHA-256 等于 B")
        if let da = decode(a), let dba = decode(backA ?? Data()), let dc = decode(c), let dbb = decode(backB ?? Data()) {
            check(da.pixels == dba.pixels, "板A 原始像素等于 A")
            check(dc.pixels == dbb.pixels, "板B 原始像素等于 B")
        } else {
            check(false, "两板回读均可解码")
        }
        // 再向板B 写第三张，确认板A 依然不变
        let d = makePNG(width: 3, height: 8, rgba: false, seed: 9)
        _ = OfficeImageClipboard.write(d, to: bb)
        check(ba.data(forType: .png) == a, "板B 再次替换后板A 仍为 A")
        end("C6")
    }

    // C7 非 PNG 源类型的信息记录（应用会额外写入重新编码的 PNG 表示）
    @MainActor static func c7(_ base: URL) {
        begin("C7", "合成非 PNG 图像（TIFF）",
              "OfficeImageClipboard.write(tiffBytes,to: 本用例唯一命名板)",
              "如实记录：源类型字节应原样回读；public.png 为应用重新编码的表示，不要求与源字节相等")
        let cs = CGColorSpace(name: CGColorSpace.sRGB) ?? CGColorSpaceCreateDeviceRGB()
        guard let ctx = CGContext(data: nil, width: 6, height: 6, bitsPerComponent: 8, bytesPerRow: 0,
                                  space: cs, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue),
              let img = ctx.makeImage() else { check(false, "合成图像生成成功"); end("C7"); return }
        let out = NSMutableData()
        guard let dest = CGImageDestinationCreateWithData(out, UTType.tiff.identifier as CFString, 1, nil) else {
            check(false, "TIFF 目标创建成功"); end("C7"); return
        }
        CGImageDestinationAddImage(dest, img, nil)
        guard CGImageDestinationFinalize(dest) else { check(false, "TIFF 编码成功"); end("C7"); return }
        let tiff = out as Data
        report("tiff-source", tiff)
        let b = newBoard("c7")
        let ok = OfficeImageClipboard.write(tiff, to: b)
        print("  via: 应用接口 OfficeImageClipboard.write")
        check(ok, "非 PNG 源 write 返回 true", "actual=\(ok)")
        let t = types(b)
        print("  readable: board.types=\(t)")
        check(t.contains("public.tiff"), "板声明源类型 public.tiff", "types=\(t)")
        let srcBack = b.data(forType: .init(UTType.tiff.identifier))
        check(srcBack == tiff, "源类型字节原样回读")
        if let pngBack = b.data(forType: .png) {
            report("png-representation", pngBack)
            check(decode(pngBack) != nil, "应用附加的 public.png 表示可解码")
            print("  note: 该 public.png 为应用重新编码的表示，bytes_equal_source=\(pngBack == tiff)（本用例不要求相等）")
        } else {
            print("  note: 板上没有 public.png 表示")
        }
        end("C7")
    }

    // MARK: 入口
    @MainActor static func main() {
        let args = CommandLine.arguments
        guard args.count >= 3 else {
            fputs("usage: mac02-clipboard-harness <base-dir> <known.png> [C1|C2|C3|C4|C5|C6|C7|all]\n", stderr)
            exit(2)
        }
        let base = URL(fileURLWithPath: args[1], isDirectory: true)
        let which = args.count >= 4 ? args[3] : "all"
        guard let d = try? Data(contentsOf: URL(fileURLWithPath: args[2])) else {
            fputs("HARNESS ERROR: cannot read known png\n", stderr)
            exit(2)
        }
        knownPNG = d
        print("harness: named-pasteboard-only; NSPasteboard.general 从不创建、读取、写入或清空")
        print("harness: known png bytes=\(d.count) sha256=\(hex(d))")
        print("harness: base dir=\(base.lastPathComponent) (绝对路径已脱敏)")

        let order = ["C1", "C2", "C3", "C4", "C5", "C6", "C7"]
        let run = which == "all" ? order : [which]
        for id in run {
            switch id {
            case "C1": c1(base)
            case "C2": c2(base)
            case "C3": c3(base)
            case "C4": c4(base)
            case "C5": c5(base)
            case "C6": c6(base)
            case "C7": c7(base)
            default:
                fputs("HARNESS ERROR: unknown case \(id)\n", stderr)
                exit(2)
            }
        }
        // 回收：只释放本 harness 新建的命名板；逐块记录释放后的可读状态（信息项，不计入必过断言）
        print("cleanup: releasing \(boards.count) named boards created by this harness")
        for b in boards {
            let prefixOK = b.name.rawValue.hasPrefix("labarchive.mac02.harness.")
            let t = (b.types ?? []).count
            b.releaseGlobally()
            print("  released: prefix_ok=\(prefixOK) types_before_release=\(t) name_len=\(b.name.rawValue.count)")
        }
        print("cleanup: 本 harness 未创建、未读取、未写入、未清空 NSPasteboard.general")
        print("TOTAL assertions=\(totalAsserts) failed=\(totalFailed) cases=\(run.joined(separator: ","))")
        print("uncovered: 通用剪贴板（未触碰，不作断言）；UI 层 PreviewClipboard.board；Quick Look 渲染；")
        print("uncovered: 非 Aqua 会话、ssh 与 launchd 后台会话；跨进程第二写入者；第 27 节性能门槛。")
        exit(totalFailed == 0 ? 0 : 2)
    }
}
