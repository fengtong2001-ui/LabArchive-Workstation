import AppKit
import WebKit
import Foundation
import CryptoKit

private func jsonData(_ value: Any) -> Data? {
    try? JSONSerialization.data(withJSONObject: value, options: [.fragmentsAllowed, .sortedKeys])
}

final class PythonBridge {
    private let process = Process()
    private let input = Pipe()
    private let output = Pipe()
    private let queue = DispatchQueue(label: "org.labarchive.mac.python-rpc")
    private let lock = NSLock()
    private var launched = false
    private var sequence = 0
    private var stderrHandle: FileHandle?
    private var stopped = false
    private var lineReader: JSONLineReader!

    init(resources: URL) throws {
        let runtimeRoot = resources.appendingPathComponent("AppRuntime", isDirectory: true)
        let bridge = runtimeRoot.appendingPathComponent("runtime/mac_bridge.py")
        guard FileManager.default.fileExists(atPath: bridge.path) else {
            throw NSError(domain: "LabArchiveHost", code: 1,
                          userInfo: [NSLocalizedDescriptionKey: "应用包内缺少 Python 桥接资源"])
        }
        let appSupport = try FileManager.default.url(for: .applicationSupportDirectory,
                                                      in: .userDomainMask, appropriateFor: nil,
                                                      create: true)
            .appendingPathComponent("LabArchiveWorkstation", isDirectory: true)
        try FileManager.default.createDirectory(at: appSupport, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        let logURL = appSupport.appendingPathComponent("runtime-stderr.log")
        FileManager.default.createFile(atPath: logURL.path, contents: nil,
                                       attributes: [.posixPermissions: 0o600])
        stderrHandle = try FileHandle(forWritingTo: logURL)
        lineReader = JSONLineReader(handle: output.fileHandleForReading)
        lineReader.reset()

        process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        process.arguments = [bridge.path]
        process.currentDirectoryURL = resources
        process.environment = [
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "LANG": ProcessInfo.processInfo.environment["LANG"] ?? "en_US.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1"
        ]
        let imageJ = resources.appendingPathComponent("ImageJ", isDirectory: true)
        process.environment?["LABARCHIVE_IMAGEJ_JAVA"] = imageJ
            .appendingPathComponent("jre-21/Contents/Home/bin/java").path
        process.environment?["LABARCHIVE_IMAGEJ_JAR"] = imageJ.appendingPathComponent("ij-1.54p.jar").path
        process.environment?["LABARCHIVE_IMAGEJ_HELPER_CLASSES"] = imageJ
            .appendingPathComponent("helper/ImageJHelper.class").path
        process.standardInput = input
        process.standardOutput = output
        process.standardError = stderrHandle
        try process.run()
        launched = true
    }

    func request(id: Any, method: String, params: [String: Any],
                 completion: @escaping ([String: Any]) -> Void) {
        queue.async { [weak self] in
            guard let self = self, self.launched, !self.stopped else {
                completion(["id": id, "ok": false, "result": NSNull(),
                            "error": ["code": "internal_error", "message": "Python 服务已关闭",
                                      "reason": "runtime_closed", "recoverable": false,
                                      "actions": ["none"]]])
                return
            }
            self.lock.lock()
            defer { self.lock.unlock() }
            let request: [String: Any] = ["id": id, "method": method, "params": params]
            guard var data = jsonData(request) else {
                completion(["id": id, "ok": false, "result": NSNull(),
                            "error": ["code": "invalid_request", "message": "请求无法编码为 JSON"]])
                return
            }
            data.append(0x0A)
            do {
                try self.input.fileHandleForWriting.write(contentsOf: data)
                let responseData = try self.readLine()
                guard let object = try JSONSerialization.jsonObject(with: responseData) as? [String: Any] else {
                    throw NSError(domain: "LabArchiveHost", code: 2,
                                  userInfo: [NSLocalizedDescriptionKey: "Python 返回了无效 JSON"])
                }
                completion(object)
            } catch {
                completion(["id": id, "ok": false, "result": NSNull(),
                            "error": ["code": "internal_error", "message": error.localizedDescription,
                                      "reason": "rpc_io_error", "recoverable": false,
                                      "actions": ["none"]]])
            }
        }
    }

    private func readLine() throws -> Data {
        try lineReader.readLine()
    }

    func shutdown() {
        queue.sync {
            guard launched, !stopped else { return }
            lock.lock()
            defer { lock.unlock() }
            stopped = true
            sequence += 1
            let request: [String: Any] = ["id": "shutdown-\(sequence)",
                                          "method": "runtime.close", "params": [:]]
            if var data = jsonData(request) {
                data.append(0x0A)
                try? input.fileHandleForWriting.write(contentsOf: data)
                _ = try? readLine()
            }
            try? input.fileHandleForWriting.close()
            if process.isRunning {
                process.waitUntilExit()
            }
            try? output.fileHandleForReading.close()
            try? stderrHandle?.close()
            stderrHandle = nil
        }
    }
}

final class WorkstationWindow: NSObject, NSWindowDelegate, WKNavigationDelegate,
                               WKScriptMessageHandler {
    private let window: NSWindow
    private let webView: WKWebView
    private let webRoot: URL
    private let bridge: PythonBridge
    private var disposed = false

    init(window: NSWindow, webView: WKWebView, webRoot: URL, bridge: PythonBridge) {
        self.window = window
        self.webView = webView
        self.webRoot = webRoot
        self.bridge = bridge
    }

    func userContentController(_ userContentController: WKUserContentController,
                               didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame,
              let object = message.body as? [String: Any],
              let method = object["method"] as? String else { return }
        let id = object["id"] ?? NSNull()
        let params = object["params"] as? [String: Any] ?? [:]
        if method == "host.openProject" {
            chooseProjectFolder(id: id)
            return
        }
        if method == "host.newDemo" {
            chooseDemoParent(id: id)
            return
        }
        if method == "host.importImages" {
            chooseImagesForImport(id: id)
            return
        }
        let allowed: Set<String> = [
            "ping", "project.summary", "project.files", "grid.open", "grid.view", "grid.edit",
            "prism.workspace",
            "prism.table.create",
            "prism.table.import_image",
            "prism.table.paste",
            "prism.table.edit",
            "prism.table.exclude",
            "prism.table.structure",
            "prism.analysis.run",
            "prism.analysis.select_for_paper",
            "prism.graph.render",
            "prism.graph.update_style",
            "prism.graph.export_svg",
            "prism.figure.create",
            "prism.figure.update",
            "prism.figure.export_svg",
            "stats.view", "stats.set_welch", "stats.configure",
            "presets.get", "presets.wb_group", "presets.palette",
            "image.open", "image.set_display", "image.profile",
            "image.profile_recompute", "image.measure_batch", "image.measure_batch_undo", "image.wb_pair_preview",
            "wb_slot.open", "wb_slot.update", "wb_slot.sync_blot", "wb_slot.send_to_prism",
            "image.roi", "image.measure",
            "image.threshold", "image.particles", "image.calibration", "measurement.point", "measurement.delete",
            "document.view", "document.open", "document.insert_text", "document.insert_citation",
            "document.citation_style", "document.upgrade_frozen", "references.view", "references.open",
            "references.merge", "history.undo", "history.redo", "files.save_draft", "files.confirm",
            "files.commit", "files.save_as", "files.reload"
        ]
        guard allowed.contains(method) else {
            deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                       "error": ["code": "permission_denied", "message": "此页面不能调用该宿主方法",
                                                 "reason": "method_not_allowed", "recoverable": false,
                                                 "actions": ["none"]]])
            return
        }
        bridge.request(id: id, method: method, params: params) { [weak self] response in
            DispatchQueue.main.async { self?.deliver(id: id, response: response) }
        }
    }

    func openProjectFromMenu() { chooseProjectFolder(id: "menu-open") }
    func newDemoFromMenu() { chooseDemoParent(id: "menu-demo") }

    private func chooseProjectFolder(id: Any) {
        let panel = NSOpenPanel()
        panel.title = "打开项目文件夹"
        panel.prompt = "打开项目"
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.begin { [weak self] result in
            guard let self = self else { return }
            guard result == .OK, let url = panel.url else {
                self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                 "error": ["code": "run_cancelled", "message": "已取消打开项目",
                                                           "reason": "user_cancelled", "recoverable": true,
                                                           "actions": ["retry"]]])
                return
            }
            self.openProject(path: url.path, id: id)
        }
    }

    private func chooseDemoParent(id: Any) {
        let panel = NSOpenPanel()
        panel.title = "选择示例项目保存位置"
        panel.prompt = "在此处创建"
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.begin { [weak self] result in
            guard let self = self else { return }
            guard result == .OK, let url = panel.url else {
                self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                 "error": ["code": "run_cancelled", "message": "已取消新建示例项目",
                                                           "reason": "user_cancelled", "recoverable": true,
                                                           "actions": ["retry"]]])
                return
            }
            self.bridge.request(id: id, method: "project.create_demo", params: ["parent": url.path]) {
                [weak self] response in
                DispatchQueue.main.async {
                    self?.deliver(id: id, response: response, projectOpened: true)
                }
            }
        }
    }

    private func chooseImagesForImport(id: Any) {
        let panel = NSOpenPanel()
        panel.title = "导入实验图片"
        panel.prompt = "导入图片"
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = true
        panel.allowedFileTypes = ["png", "tif", "tiff", "jpg", "jpeg"]
        panel.allowsOtherFileTypes = false
        panel.begin { [weak self] result in
            guard let self = self else { return }
            guard result == .OK else {
                self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                 "error": ["code": "run_cancelled", "message": "已取消导入图片",
                                                           "reason": "user_cancelled", "recoverable": true,
                                                           "actions": ["retry"]]])
                return
            }
            let paths = panel.urls.map { $0.path }
            guard !paths.isEmpty else {
                self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                 "error": ["code": "run_cancelled", "message": "未选择图片",
                                                           "reason": "user_cancelled", "recoverable": true,
                                                           "actions": ["retry"]]])
                return
            }
            self.bridge.request(id: id, method: "project.import_images", params: ["paths": paths]) {
                [weak self] response in
                DispatchQueue.main.async {
                    self?.deliver(id: id, response: response, projectOpened: true)
                }
            }
        }
    }

    private func openProject(path: String, id: Any) {
        bridge.request(id: id, method: "project.open", params: ["path": path]) { [weak self] response in
            DispatchQueue.main.async { self?.deliver(id: id, response: response, projectOpened: true) }
        }
    }

    private func deliver(id: Any, response: [String: Any], projectOpened: Bool = false) {
        guard !disposed, let data = jsonData(response),
              let json = String(data: data, encoding: .utf8) else { return }
        let idText = jsonData(id).flatMap { String(data: $0, encoding: .utf8) } ?? "null"
        let script = projectOpened ? "window.__projectOpened(\(json));" :
            "window.__labReply(\(idText),\(json));"
        webView.evaluateJavaScript(script, completionHandler: nil)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url, url.isFileURL,
              url.standardizedFileURL.path.hasPrefix(webRoot.standardizedFileURL.path + "/") ||
                url.standardizedFileURL == webRoot.appendingPathComponent("app.html").standardizedFileURL else {
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func dispose() {
        guard !disposed else { return }
        disposed = true
        webView.stopLoading()
        webView.navigationDelegate = nil
        webView.uiDelegate = nil
        webView.configuration.userContentController.removeScriptMessageHandler(forName: "labarchive")
        window.contentView = nil
        bridge.shutdown()
    }

    func windowWillClose(_ notification: Notification) { dispose() }
}

final class AppController: NSObject, NSApplicationDelegate {
    private var host: WorkstationWindow?
    private var bridge: PythonBridge?
    private var mainWindow: NSWindow?

    func applicationDidFinishLaunching(_ notification: Notification) {
        do {
            guard let resources = Bundle.main.resourceURL else { throw NSError(domain: "LabArchiveHost", code: 5) }
            let webRoot = resources.appendingPathComponent("Web", isDirectory: true)
            let html = webRoot.appendingPathComponent("app.html")
            let htmlData = try Data(contentsOf: html)
            _ = SHA256.hash(data: htmlData)
            let bridge = try PythonBridge(resources: resources)
            self.bridge = bridge
            let controller = WKUserContentController()
            let configuration = WKWebViewConfiguration()
            configuration.userContentController = controller
            let web = WKWebView(frame: .zero, configuration: configuration)
            let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1360, height: 900),
                                  styleMask: [.titled, .closable, .miniaturizable, .resizable],
                                  backing: .buffered, defer: false)
            window.title = "实验档案工作站"
            window.minSize = NSSize(width: 960, height: 680)
            window.center()
            window.contentView = web
            let host = WorkstationWindow(window: window, webView: web, webRoot: webRoot, bridge: bridge)
            self.host = host
            window.delegate = host
            web.navigationDelegate = host
            controller.add(host, name: "labarchive")
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
            web.loadFileURL(html, allowingReadAccessTo: webRoot)
            mainWindow = window
            installMenus()
        } catch {
            let alert = NSAlert()
            alert.messageText = "实验档案工作站启动失败"
            alert.informativeText = error.localizedDescription
            alert.runModal()
            NSApp.terminate(nil)
        }
    }

    private func installMenus() {
        let menu = NSMenu()
        let appItem = NSMenuItem()
        menu.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "关于实验档案工作站", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "退出实验档案工作站", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        let fileItem = NSMenuItem()
        menu.addItem(fileItem)
        let fileMenu = NSMenu(title: "文件")
        let openItem = NSMenuItem(title: "打开项目文件夹…", action: #selector(openProjectMenu), keyEquivalent: "o")
        openItem.target = self
        fileMenu.addItem(openItem)
        let demoItem = NSMenuItem(title: "新建示例项目…", action: #selector(newDemoMenu), keyEquivalent: "")
        demoItem.target = self
        fileMenu.addItem(demoItem)
        fileItem.submenu = fileMenu
        NSApp.mainMenu = menu
    }

    @objc private func openProjectMenu() {
        host?.openProjectFromMenu()
    }

    @objc private func newDemoMenu() {
        host?.newDemoFromMenu()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) {
        host?.dispose()
        bridge?.shutdown()
    }
}

@main
enum WorkstationMain {
    static func main() {
        let app = NSApplication.shared
        let delegate = AppController()
        app.delegate = delegate
        app.setActivationPolicy(.regular)
        withExtendedLifetime(delegate) { app.run() }
    }
}
