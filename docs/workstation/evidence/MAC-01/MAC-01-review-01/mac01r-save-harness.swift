// MAC-01-review-01 独立保存路径 harness（验收员自写；不属于应用源码，不修改任何正式源文件）。
// 与恢复副本的同一份 mac/*.swift 一起编译（-D LAB_DESK_ROOM 仅去掉 ArchiveApp.swift 的 @main 入口），
// 全部断言实际经过 mac/OriginalSave.swift 的 ArchiveOriginalSave.run / openSnapshot /
// availableBackupDirectory，以及 FolderArchive.index、FolderWriteTarget、ArchiveEditable.load，
// 不复写写入逻辑；夹具与断言均为本会话自建，不复用施工夹具数据。
//
// 用法：
//   xcrun --sdk macosx swiftc -parse-as-library -swift-version 5 -O -D LAB_DESK_ROOM \
//     -sdk "$(xcrun --sdk macosx --show-sdk-path)" -target arm64-apple-macos13.0 \
//     <restore>/mac/*.swift mac01r-save-harness.swift -o mac01r-save-harness
//   ./mac01r-save-harness <base-dir> [R1|R2|R3|R4|R5|R6|R7|all]
//
// 只使用合成数据；每个用例在 <base-dir>/<用例号> 下自建夹具；不读用户实验目录；
// 不用任何剪贴板；权限负测只 chmod 本 harness 自建的临时文件与临时目录。
//
// 退出码：0 = 所选用例全部断言通过；2 = 有断言失败或 harness 自身出错。
import Foundation
import CryptoKit

@main struct Mac01ReviewHarness {
    static var caseAsserts = 0
    static var caseFailed = 0
    static var totalAsserts = 0
    static var totalFailed = 0

    // MARK: 工具
    static func sha(_ d: Data) -> String {
        SHA256.hash(data: d).map { String(format: "%02x", $0) }.joined()
    }
    static func sha(_ url: URL) -> String {
        guard let d = try? Data(contentsOf: url) else { return "unreadable" }
        return sha(d)
    }
    static func names(_ dir: URL) -> Set<String> {
        Set((try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? [])
    }
    static func statOf(_ url: URL) -> stat? {
        var info = stat()
        guard lstat(url.path, &info) == 0 else { return nil }
        return info
    }
    static func mode(_ url: URL) -> String {
        guard let i = statOf(url) else { return "none" }
        return String(format: "%04o", i.st_mode & 0o7777)
    }
    static func inode(_ url: URL) -> String {
        guard let i = statOf(url) else { return "none" }
        return "\(i.st_dev):\(i.st_ino)"
    }
    static func size(_ url: URL) -> Int {
        guard let i = statOf(url) else { return -1 }
        return Int(i.st_size)
    }
    static func check(_ ok: Bool, _ what: String, _ detail: String = "") {
        caseAsserts += 1; totalAsserts += 1
        if ok { print("  assert[\(caseAsserts)] PASS \(what) \(detail)") }
        else { caseFailed += 1; totalFailed += 1; print("  assert[\(caseAsserts)] FAIL \(what) \(detail)") }
    }
    static func begin(_ id: String, policy: String, input: String, call: String, expect: String) {
        caseAsserts = 0; caseFailed = 0
        print("CASE \(id) policy=\(policy)")
        print("  input: \(input)")
        print("  call: \(call)")
        print("  expect: \(expect)")
    }
    static func end(_ id: String) {
        print("  result: \(caseFailed == 0 ? "PASS" : "FAIL") (\(caseAsserts - caseFailed)/\(caseAsserts) assertions) case=\(id)")
    }
    static func noStaging(_ dir: URL) -> Bool {
        names(dir).allSatisfy {
            !$0.hasPrefix(".labarchive-save-") && !$0.hasPrefix(".labarchive-new-") && !$0.hasPrefix(".labarchive-result-")
        }
    }

    // 每用户临时目录基线：应用私有工作目录前缀（覆盖保存路径、副本路径与自检夹具前缀）
    static var baselineTemp: Set<String> = []
    static func tempEntries() -> Set<String> {
        let dir = FileManager.default.temporaryDirectory
        let all = (try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []
        return Set(all.filter {
            $0.hasPrefix("LabArchive-") || $0.hasPrefix("labarchive-") || $0.hasPrefix("FolderArchiveTest-")
        })
    }
    static func newTemp() -> Set<String> { tempEntries().subtracting(baselineTemp) }
    static func noNewTemp() -> Bool { newTemp().isEmpty }

    struct Fixtures {
        let root: URL, expA: URL, expB: URL, outside: URL
        let target: URL, twin: URL, witness: URL, outFile: URL
    }

    // 本会话自建合成数据（与施工夹具内容不同）
    static let dOld = Data("编号,数值\nA1,10\n".utf8)        // 写前原件
    static let dNew = Data("编号,数值\nA1,20\n".utf8)        // 合法回写内容
    static let dExt = Data("编号,数值\n外部,99\n".utf8)      // 外部并发改动
    static let dTwin = Data("编号,数值\nB1,33\n".utf8)       // 同名异路径文件
    static let dWitness = Data("说明,不变\n1,1\n".utf8)      // 同目录旁证
    static let dOut = Data("编号,数值\n根外,77\n".utf8)      // 根目录外同名文件

    static func makeFixtures(_ base: URL, _ tag: String) throws -> Fixtures {
        let fm = FileManager.default
        let dir = base.appendingPathComponent(tag, isDirectory: true)
        if fm.fileExists(atPath: dir.path), !names(dir).isEmpty {
            throw ReadIssue("用例目录非空，拒绝复用：\(tag)")
        }
        let root = dir.appendingPathComponent("档案", isDirectory: true)
        let expA = root.appendingPathComponent("实验一", isDirectory: true)
        let expB = root.appendingPathComponent("实验二", isDirectory: true)
        let outside = dir.appendingPathComponent("根外", isDirectory: true)
        for p in [expA, expB, outside] { try fm.createDirectory(at: p, withIntermediateDirectories: true) }
        let target = expA.appendingPathComponent("数据.csv")
        let twin = expB.appendingPathComponent("数据.csv")
        let witness = expA.appendingPathComponent("说明.csv")
        let outFile = outside.appendingPathComponent("数据.csv")
        try dOld.write(to: target); try dTwin.write(to: twin)
        try dWitness.write(to: witness); try dOut.write(to: outFile)
        for p in [target, twin, witness, outFile] {
            try fm.setAttributes([.posixPermissions: 0o640], ofItemAtPath: p.path)
        }
        return Fixtures(root: root, expA: expA, expB: expB, outside: outside,
                        target: target, twin: twin, witness: witness, outFile: outFile)
    }

    static func backupDir(_ f: Fixtures) -> URL {
        f.expA.appendingPathComponent(ArchiveOriginalSave.backupFolder, isDirectory: true)
    }

    // MARK: R1 默认不写
    static func r1(_ base: URL) throws {
        let f = try makeFixtures(base, "R1")
        let h = [sha(f.target), sha(f.twin), sha(f.witness), sha(f.outFile)]
        begin("R1", policy: "默认不写",
              input: "合成 CSV 数据.csv（实验一，0640）；同名异路径 实验二/数据.csv；同目录旁证 说明.csv；根外同名 数据.csv",
              call: "FolderArchive.index(root) + ArchiveOriginalSave.openSnapshot(source, within: FolderWriteTarget) ×2 + availableBackupDirectory",
              expect: "只读打开与索引不改动任何字节、不建备份夹、备份发现为空、目录条目不变、无暂存与新增私有工作目录")
        let snapshot = try FolderArchive.index(f.root)
        let writeTarget = try FolderWriteTarget(f.expA, root: f.root)
        let opened1 = try ArchiveOriginalSave.openSnapshot(f.target, within: writeTarget)
        let opened2 = try ArchiveOriginalSave.openSnapshot(f.target, within: writeTarget)
        check(snapshot.sections[FolderArchive.canonical(f.expA)]?.count == 2, "索引读到实验一两个文件")
        check(opened1.0 == opened2.0, "两次只读打开得到同一文件戳（读取幂等）")
        check(opened1.0.permissions & 0o777 == 0o640, "快照戳记录权限 0640",
              "got=\(String(format: "%04o", opened1.0.permissions & 0o777))")
        if case .delimited = opened1.1 { check(true, "只读打开得到 CSV 文档") }
        else { check(false, "只读打开得到 CSV 文档") }
        check(sha(f.target) == h[0], "目标字节不变", "sha256=\(h[0].prefix(16))")
        check(sha(f.twin) == h[1], "同名异路径文件不变", "sha256=\(h[1].prefix(16))")
        check(sha(f.witness) == h[2], "同目录旁证不变")
        check(sha(f.outFile) == h[3], "根目录外同名文件不变")
        check(!FileManager.default.fileExists(atPath: backupDir(f).path), "未创建备份夹")
        check(ArchiveOriginalSave.availableBackupDirectory(experiment: f.expA, root: f.root) == nil, "备份发现返回空")
        check(names(f.expA) == ["数据.csv", "说明.csv"], "实验一条目集合不变", names(f.expA).sorted().joined(separator: ","))
        check(noStaging(f.expA), "实验一无暂存文件")
        check(noNewTemp(), "每用户临时目录无新增私有工作目录", newTemp().sorted().joined(separator: ","))
        end("R1")
    }

    // MARK: R2 明确允许才写
    static func r2(_ base: URL) throws {
        let f = try makeFixtures(base, "R2")
        let hTwin = sha(f.twin), hWitness = sha(f.witness), hOut = sha(f.outFile)
        let originalMode = mode(f.target)
        let inodeBefore = inode(f.target)
        begin("R2", policy: "明确允许才写",
              input: "目标 实验一/数据.csv（0640，sha256=\(sha(dOld).prefix(16))），期望戳=当前；回写内容 sha256=\(sha(dNew).prefix(16))",
              call: "ArchiveOriginalSave.run(source:root:expected:write:)",
              expect: "目标变为新内容；写前备份逐字节等于旧内容；备份落在同实验目录的私有备份夹；目标权限保留；同名异路径/旁证/根外哈希不变；原子替换（inode 变化）")
        let stamp = try EditAuxSourceStamp(f.target)
        var saved: ArchiveOriginalSave.Saved?
        var failure = ""
        do {
            saved = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stamp) {
                try dNew.write(to: $0, options: .withoutOverwriting)
            }
        } catch { failure = error.localizedDescription }
        guard let saved else {
            check(false, "保存调用成功", failure)
            end("R2"); return
        }
        check(failure.isEmpty, "保存调用成功")
        check(try Data(contentsOf: f.target) == dNew, "目标写回新内容", "sha256=\(sha(f.target).prefix(16))")
        check(try Data(contentsOf: saved.backup) == dOld, "写前备份逐字节等于旧内容", "sha256=\(sha(saved.backup).prefix(16))")
        check(saved.backup.deletingLastPathComponent().standardizedFileURL == backupDir(f).standardizedFileURL,
              "备份位于同实验目录的备份夹", saved.backup.lastPathComponent)
        check(mode(backupDir(f)) == "0700", "备份夹权限 0700", mode(backupDir(f)))
        check(mode(saved.backup) == originalMode, "备份文件权限位与写前原件一致（实测记录）",
              "backup=\(mode(saved.backup)) original=\(originalMode)")
        check(mode(f.target) == originalMode, "目标权限保留", mode(f.target))
        check((saved.stamp?.permissions ?? 0) & 0o777 == 0o640, "返回戳权限 0640",
              String(format: "%04o", (saved.stamp?.permissions ?? 0) & 0o777))
        check(saved.stamp != nil, "返回戳非空（保存后文件未再变化）")
        check(inode(f.target) != inodeBefore, "目标 inode 变化（原子替换而非就地改写）",
              "before=\(inodeBefore) after=\(inode(f.target))")
        check(sha(f.twin) == hTwin, "同名异路径文件哈希不变")
        check(sha(f.witness) == hWitness, "旁证文件哈希不变")
        check(sha(f.outFile) == hOut, "根目录外同名文件哈希不变")
        check(ArchiveOriginalSave.availableBackupDirectory(experiment: f.expA, root: f.root) != nil, "备份夹可被发现")
        check(ArchiveOriginalSave.availableBackupDirectory(experiment: f.expB, root: f.root) == nil, "未保存的实验二无备份夹")
        check(names(f.expB) == ["数据.csv"], "实验二条目集合不变", names(f.expB).sorted().joined(separator: ","))
        check(noStaging(f.expA), "实验一无暂存文件")
        check(noNewTemp(), "每用户临时目录无新增私有工作目录", newTemp().sorted().joined(separator: ","))
        end("R2")
    }

    // MARK: R3 冲突不覆盖
    static func r3(_ base: URL) throws {
        let f = try makeFixtures(base, "R3")
        begin("R3", policy: "冲突不覆盖",
              input: "先成功保存一次生成备份；外部改写目标后用过期戳再存；另一次在写入闭包内由外部改写目标",
              call: "ArchiveOriginalSave.run(source:root:expected:write:)（过期戳 / 暂存期外部写入）",
              expect: "两次都被拒绝；目标保留外部写入字节且 inode 不变；备份夹条目不新增；同名异路径与根外文件不变；无暂存与新增私有工作目录")
        let first = try EditAuxSourceStamp(f.target)
        _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: first) {
            try dNew.write(to: $0, options: .withoutOverwriting)
        }
        let backupsBefore = names(backupDir(f))
        let stale = try EditAuxSourceStamp(f.target)
        try dExt.write(to: f.target)                                   // 外部改写，使 stale 过期
        let inodeAfterExternal = inode(f.target)
        let hTwin = sha(f.twin), hOut = sha(f.outFile)
        var rejected = false, message = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stale) {
                try dOld.write(to: $0, options: .withoutOverwriting)
            }
        } catch { rejected = true; message = error.localizedDescription }
        check(rejected, "过期版本被拒绝", message)
        check(try Data(contentsOf: f.target) == dExt, "目标保留外部写入字节", "sha256=\(sha(f.target).prefix(16))")
        check(inode(f.target) == inodeAfterExternal, "冲突后目标 inode 未变（未发生替换）", inode(f.target))
        check(names(backupDir(f)) == backupsBefore, "冲突后不新增备份",
              names(backupDir(f)).sorted().joined(separator: ","))

        let fresh = try EditAuxSourceStamp(f.target)
        var raceRejected = false, raceMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: fresh) { candidate in
                try dNew.write(to: candidate, options: .withoutOverwriting)
                try dOld.write(to: f.target)                           // 外部在暂存期间写入
            }
        } catch { raceRejected = true; raceMessage = error.localizedDescription }
        let inodeAfterRace = inode(f.target)
        check(raceRejected, "暂存期外部写入被拒绝", raceMessage)
        check(try Data(contentsOf: f.target) == dOld, "目标保留暂存期外部字节", "sha256=\(sha(f.target).prefix(16))")
        check(names(backupDir(f)) == backupsBefore, "暂存冲突后不新增备份")
        check(sha(f.twin) == hTwin && sha(f.outFile) == hOut, "同名异路径与根外文件不变")
        check(noStaging(f.expA), "实验一无暂存文件")
        check(noNewTemp(), "每用户临时目录无新增私有工作目录", newTemp().sorted().joined(separator: ","))
        _ = inodeAfterRace
        end("R3")
    }

    // MARK: R4 备份可恢复
    static func r4(_ base: URL) throws {
        let f = try makeFixtures(base, "R4")
        begin("R4", policy: "备份可恢复",
              input: "成功保存一次后取出备份；按用户方式把备份字节拷回原路径（应用本身只提供在访达打开备份夹，无应用内恢复接口）；再用应用读取路径重开",
              call: "ArchiveOriginalSave.run(...) → 备份字节核对 → 文件级恢复 → ArchiveEditable.load(target) 重开 → 再次保存",
              expect: "备份逐字节等于写前原件；恢复后目标哈希等于写前原件；重开读到写前内容；备份文件未被恢复动作改动；再次保存生成独立新备份")
        let stamp = try EditAuxSourceStamp(f.target)
        let saved = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stamp) {
            try dNew.write(to: $0, options: .withoutOverwriting)
        }
        let backupHash = sha(saved.backup)
        check(try Data(contentsOf: saved.backup) == dOld, "备份逐字节等于写前原件", "sha256=\(backupHash.prefix(16))")
        if case .delimited(let after) = try ArchiveEditable.load(f.target) {
            check(after.rows.last == ["A1", "20"], "写后重开读到新内容", after.rows.last?.joined(separator: "|") ?? "nil")
        } else { check(false, "写后重开为 CSV") }
        try Data(contentsOf: saved.backup).write(to: f.target)        // 用户方式恢复
        check(sha(f.target) == sha(dOld), "恢复后目标哈希等于写前原件", "sha256=\(sha(f.target).prefix(16))")
        if case .delimited(let reopened) = try ArchiveEditable.load(f.target) {
            check(reopened.rows.last == ["A1", "10"], "恢复后重开读到写前内容", reopened.rows.last?.joined(separator: "|") ?? "nil")
        } else { check(false, "恢复后重开为 CSV") }
        check(sha(saved.backup) == backupHash, "备份文件未被恢复动作改动")
        check(ArchiveOriginalSave.availableBackupDirectory(experiment: f.expA, root: f.root) != nil, "备份夹仍可被发现")
        let stamp2 = try EditAuxSourceStamp(f.target)
        let second = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stamp2) {
            try dNew.write(to: $0, options: .withoutOverwriting)
        }
        check(try Data(contentsOf: second.backup) == dOld, "恢复后再保存的备份等于写前原件")
        check(second.backup != saved.backup, "两次备份互不覆盖", second.backup.lastPathComponent)
        check(names(backupDir(f)).count == 2, "备份夹内两份独立备份", names(backupDir(f)).sorted().joined(separator: ","))
        check(noStaging(f.expA), "实验一无暂存文件")
        check(noNewTemp(), "每用户临时目录无新增私有工作目录", newTemp().sorted().joined(separator: ","))
        end("R4")
    }

    // MARK: R5 取消（写入方中止）
    static func r5(_ base: URL) throws {
        let f = try makeFixtures(base, "R5")
        let before = sha(f.target)
        let inodeBefore = inode(f.target)
        begin("R5", policy: "取消（写入方中止）",
              input: "期望戳=当前；写入闭包先写出候选再抛出「用户取消保存」",
              call: "ArchiveOriginalSave.run(source:root:expected:write:)",
              expect: "整体失败且错误如实报告；目标字节与 inode 不变；不产生备份夹与备份文件；无暂存文件与新增私有工作目录")
        let stamp = try EditAuxSourceStamp(f.target)
        var cancelled = false, message = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stamp) { candidate in
                try dNew.write(to: candidate, options: .withoutOverwriting)
                throw ReadIssue("用户取消保存")
            }
        } catch { cancelled = true; message = error.localizedDescription }
        check(cancelled, "取消后保存失败", message)
        check(!message.isEmpty && !message.contains("已保存"), "错误如实报告且未伪装成功", message)
        print("  note: 取消错误原文是否含「未覆盖」= \(message.contains("未覆盖"))")
        check(sha(f.target) == before, "目标字节不变", "sha256=\(before.prefix(16))")
        check(inode(f.target) == inodeBefore, "目标 inode 未变", inode(f.target))
        check(names(f.expA) == ["数据.csv", "说明.csv"], "实验一条目集合不变", names(f.expA).sorted().joined(separator: ","))
        check(!FileManager.default.fileExists(atPath: backupDir(f).path), "取消后不留下备份夹")
        check(noStaging(f.expA), "实验一无暂存文件")
        check(noNewTemp(), "每用户临时目录无新增私有工作目录", newTemp().sorted().joined(separator: ","))
        end("R5")
    }

    // MARK: R6 越界链接拒绝
    static func r6(_ base: URL) throws {
        let f = try makeFixtures(base, "R6")
        let fm = FileManager.default
        begin("R6", policy: "越界链接拒绝",
              input: "a) 源是符号链接指向根外同名文件；b) 备份夹是符号链接指向根外目录；c) 目标本身位于档案根之外",
              call: "ArchiveOriginalSave.run(source:root:expected:write:)",
              expect: "三种情形全部拒绝；根外目录无新增文件；目标与根外文件字节不变；实验目录无暂存与备份残留")
        let outBefore = names(f.outside), outHash = sha(f.outFile), targetHash = sha(f.target)
        let link = f.expA.appendingPathComponent("链接.csv")
        try fm.createSymbolicLink(at: link, withDestinationURL: f.outFile)
        var aRejected = false, aMessage = ""
        do {
            let s = try EditAuxSourceStamp(link)
            _ = try ArchiveOriginalSave.run(source: link, root: f.root, expected: s) {
                try dNew.write(to: $0, options: .withoutOverwriting)
            }
        } catch { aRejected = true; aMessage = error.localizedDescription }
        check(aRejected, "符号链接源被拒绝", aMessage)
        check(sha(f.outFile) == outHash, "链接指向的根外文件不变")

        let badBackup = backupDir(f)
        try fm.createSymbolicLink(at: badBackup, withDestinationURL: f.outside)
        let stamp = try EditAuxSourceStamp(f.target)
        var bRejected = false, bMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stamp) {
                try dNew.write(to: $0, options: .withoutOverwriting)
            }
        } catch { bRejected = true; bMessage = error.localizedDescription }
        check(bRejected, "备份夹为链接时被拒绝", bMessage)
        check(sha(f.target) == targetHash, "目标字节不变")
        check(names(f.outside) == outBefore, "根外目录无新增文件", names(f.outside).sorted().joined(separator: ","))

        let outStamp = try EditAuxSourceStamp(f.outFile)
        var cRejected = false, cMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.outFile, root: f.root, expected: outStamp) {
                try dNew.write(to: $0, options: .withoutOverwriting)
            }
        } catch { cRejected = true; cMessage = error.localizedDescription }
        check(cRejected, "档案根之外的目标被拒绝", cMessage)
        check(sha(f.outFile) == outHash, "根外文件不变")
        check(names(f.outside) == outBefore, "根外目录仍无新增文件", names(f.outside).sorted().joined(separator: ","))
        check(noStaging(f.expA), "实验一无暂存文件")
        check(noNewTemp(), "每用户临时目录无新增私有工作目录", newTemp().sorted().joined(separator: ","))
        end("R6")
    }

    // MARK: R7 无权写入拒绝
    static func r7(_ base: URL) throws {
        let f = try makeFixtures(base, "R7")
        let fm = FileManager.default
        begin("R7", policy: "无权写入拒绝",
              input: "a) 目标权限 0444；b) 所在目录权限 0500；c) 目标存在第二个硬链接；d) 备份夹权限 0755（非当前用户私有）",
              call: "ArchiveOriginalSave.run(source:root:expected:write:) / availableBackupDirectory",
              expect: "四种情形全部拒绝；目标与硬链接对端字节不变；不产生备份；无暂存与新增私有工作目录")
        // a) 0444
        try fm.setAttributes([.posixPermissions: 0o444], ofItemAtPath: f.target.path)
        let aHash = sha(f.target), aInode = inode(f.target)
        let aStamp = try EditAuxSourceStamp(f.target)
        var aRejected = false, aMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: aStamp) {
                try dNew.write(to: $0, options: .withoutOverwriting)
            }
        } catch { aRejected = true; aMessage = error.localizedDescription }
        check(aRejected, "0444 只读文件被拒绝", aMessage)
        print("  note: 0444 错误原文是否含「未覆盖」= \(aMessage.contains("未覆盖"))，是否含「另存副本」= \(aMessage.contains("另存副本"))")
        check(sha(f.target) == aHash && inode(f.target) == aInode, "0444 目标字节与 inode 不变")
        try fm.setAttributes([.posixPermissions: 0o640], ofItemAtPath: f.target.path)

        // b) 0500 目录
        try fm.setAttributes([.posixPermissions: 0o500], ofItemAtPath: f.expA.path)
        let bHash = sha(f.target), bInode = inode(f.target)
        let bStamp = try EditAuxSourceStamp(f.target)
        var bRejected = false, bMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: bStamp) {
                try dNew.write(to: $0, options: .withoutOverwriting)
            }
        } catch { bRejected = true; bMessage = error.localizedDescription }
        check(bRejected, "只读目录内保存被拒绝", bMessage)
        check(sha(f.target) == bHash && inode(f.target) == bInode, "只读目录场景目标字节与 inode 不变")
        try fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: f.expA.path)

        // c) 硬链接
        let hard = f.expA.appendingPathComponent("硬链接.csv")
        try fm.linkItem(at: f.target, to: hard)
        let cHash = sha(f.target), cInode = inode(f.target)
        let cStamp = try EditAuxSourceStamp(f.target)
        var cRejected = false, cMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: cStamp) {
                try dNew.write(to: $0, options: .withoutOverwriting)
            }
        } catch { cRejected = true; cMessage = error.localizedDescription }
        check(cRejected, "多硬链接目标被拒绝", cMessage)
        print("  note: 硬链接错误原文是否含「未覆盖」= \(cMessage.contains("未覆盖"))，是否含「另存副本」= \(cMessage.contains("另存副本"))")
        check(sha(f.target) == cHash && sha(hard) == cHash && inode(f.target) == cInode, "目标与硬链接对端字节不变")
        check(names(f.expA) == ["数据.csv", "硬链接.csv", "说明.csv"], "实验一条目集合不变",
              names(f.expA).sorted().joined(separator: ","))
        check(!fm.fileExists(atPath: backupDir(f).path), "未创建备份夹")
        try fm.removeItem(at: hard)

        // d) 备份夹权限过宽
        try fm.createDirectory(at: backupDir(f), withIntermediateDirectories: false,
                               attributes: [.posixPermissions: 0o755])
        check(ArchiveOriginalSave.availableBackupDirectory(experiment: f.expA, root: f.root) == nil,
              "权限过宽的备份夹不被发现", mode(backupDir(f)))
        let dHash = sha(f.target), dInode = inode(f.target)
        let dStamp = try EditAuxSourceStamp(f.target)
        var dRejected = false, dMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: dStamp) {
                try dNew.write(to: $0, options: .withoutOverwriting)
            }
        } catch { dRejected = true; dMessage = error.localizedDescription }
        check(dRejected, "权限过宽的备份夹下保存被拒绝", dMessage)
        check(sha(f.target) == dHash && inode(f.target) == dInode, "该场景目标字节与 inode 不变")
        check(names(backupDir(f)).isEmpty, "权限过宽的备份夹内无备份文件", names(backupDir(f)).sorted().joined(separator: ","))
        check(noStaging(f.expA), "实验一无暂存文件")
        check(noNewTemp(), "每用户临时目录无新增私有工作目录", newTemp().sorted().joined(separator: ","))
        end("R7")
    }

    static func main() {
        let args = CommandLine.arguments
        guard args.count >= 2 else {
            fputs("usage: mac01r-save-harness <base-dir> [R1..R7|all]\n", stderr); exit(2)
        }
        let base = URL(fileURLWithPath: args[1], isDirectory: true)
        let which = args.count >= 3 ? args[2] : "all"
        let all = ["R1", "R2", "R3", "R4", "R5", "R6", "R7"]
        let selected = which == "all" ? all : all.filter { $0 == which }
        guard !selected.isEmpty else {
            fputs("unknown case: \(which)\n", stderr); exit(2)
        }
        baselineTemp = tempEntries()
        let envTmp = ProcessInfo.processInfo.environment["TMPDIR"] ?? ""
        let appTmp = FileManager.default.temporaryDirectory.standardizedFileURL.path
        let envTmpPath = envTmp.isEmpty ? "" : URL(fileURLWithPath: envTmp).standardizedFileURL.path
        print("harness-cases:", selected.joined(separator: ","))
        print("app-temporary-directory-equals-TMPDIR:", appTmp == envTmpPath)
        print("pre-existing-private-temp-entries:", baselineTemp.count)
        do {
            try FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
            for id in selected {
                switch id {
                case "R1": try r1(base)
                case "R2": try r2(base)
                case "R3": try r3(base)
                case "R4": try r4(base)
                case "R5": try r5(base)
                case "R6": try r6(base)
                default: try r7(base)
                }
            }
            print("SUMMARY cases=\(selected.count) asserts=\(totalAsserts) failed=\(totalFailed)")
            print("post-run-new-private-temp-entries:", newTemp().sorted().joined(separator: ","))
            exit(totalFailed == 0 ? 0 : 2)
        } catch {
            fputs("HARNESS ERROR: \(error.localizedDescription)\n", stderr)
            print("SUMMARY cases=\(selected.count) asserts=\(totalAsserts) failed=\(totalFailed) aborted=true")
            exit(2)
        }
    }
}
