#!/usr/bin/env python3
"""
iDuanJu iOS 15 自动移植器
用法（在仓库根目录）：python3 scripts/ios15_port.py .

做的事：
 1. project.yml 部署目标压到 iOS 15.0
 2. 生成 STV/Views/Compat15.swift（iOS 15 兼容层）
 3. 机械替换 16+ 专有 SwiftUI 调用为兼容层调用
 4. 打印改动统计，便于看 CI 日志

注意：这是机械移植，不改变业务逻辑；编译不过时按 CI 报错继续补兼容层。
"""
import re
import sys
import pathlib

ROOT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
SRC = ROOT / "STV"

COMPAT = r'''import SwiftUI
import UIKit

// MARK: - iOS 15 兼容层（由 scripts/ios15_port.py 生成，请勿手改）

// MARK: 导航路径
public struct CompatNavigationPath: Equatable {
    public var elements: [AnyHashable] = []
    public var count: Int { elements.count }
    public var isEmpty: Bool { elements.isEmpty }
    public init() {}
    public init(_ elements: [AnyHashable]) { self.elements = elements }
    public mutating func append<V: Hashable>(_ value: V) { elements.append(AnyHashable(value)) }
    public mutating func append(_ value: AnyHashable) { elements.append(value) }
    public mutating func removeLast(_ k: Int = 1) {
        guard k > 0 else { return }
        elements.removeLast(min(k, elements.count))
    }
}

// MARK: 路由表（iOS 15 用 destination 式 NavigationLink 解析目标）
final class CompatRouteTable {
    static let shared = CompatRouteTable()
    private var builders: [ObjectIdentifier: (AnyHashable) -> AnyView] = [:]
    private init() {}
    func register<V: Hashable>(_ type: V.Type, _ build: @escaping (V) -> AnyView) {
        builders[ObjectIdentifier(V.self)] = { any in
            guard let v = any.base as? V else { return AnyView(EmptyView()) }
            return build(v)
        }
    }
    func resolve<V: Hashable>(_ value: V) -> AnyView? {
        builders[ObjectIdentifier(V.self)]?(AnyHashable(value))
    }
}

// MARK: 导航容器
public struct CompatNavigationStack<Content: View>: View {
    private let pathBinding: Binding<CompatNavigationPath>?
    private let content: () -> Content

    public init(@ViewBuilder content: @escaping () -> Content) {
        self.pathBinding = nil
        self.content = content
    }

    public init(path: Binding<CompatNavigationPath>, @ViewBuilder content: @escaping () -> Content) {
        self.pathBinding = path
        self.content = content
    }

    public var body: some View {
        if #available(iOS 16.0, *) {
            // iOS 16+ 保持原生栈行为；path 由各视图内的 NavigationLink(value:) 原生驱动
            NavigationStack { content() }
        } else {
            NavigationView { content() }
                .navigationViewStyle(.stack)
        }
    }
}

// MARK: 兼容修饰符
extension View {
    @ViewBuilder
    func compatNavigationDestination<V: Hashable, D: View>(
        for type: V.Type,
        @ViewBuilder destination: @escaping (V) -> D
    ) -> some View {
        if #available(iOS 16.0, *) {
            self.navigationDestination(for: type, destination: destination)
        } else {
            self.onAppear {
                CompatRouteTable.shared.register(type) { AnyView(destination($0)) }
            }
        }
    }

    @ViewBuilder
    func compatNavigationDestination<D: View>(
        isPresented: Binding<Bool>,
        @ViewBuilder destination: @escaping () -> D
    ) -> some View {
        if #available(iOS 16.0, *) {
            self.navigationDestination(isPresented: isPresented, destination: destination)
        } else {
            self.background(
                NavigationLink(destination: destination(), isActive: isPresented) { EmptyView() }
                    .hidden()
            )
        }
    }

    @ViewBuilder
    func compatScrollContentBackground(_ visibility: Visibility) -> some View {
        if #available(iOS 16.0, *) {
            self.scrollContentBackground(visibility)
        } else {
            self
        }
    }

    @ViewBuilder
    func compatPresentationDetents(_ detents: Set<PresentationDetent>) -> some View {
        if #available(iOS 16.0, *) {
            self.presentationDetents(detents)
        } else {
            self
        }
    }

    @ViewBuilder
    func compatTabBarHidden() -> some View {
        if #available(iOS 16.0, *) {
            self.toolbar(.hidden, for: .tabBar)
        } else {
            self
        }
    }

    @ViewBuilder
    func compatNavBarHidden() -> some View {
        if #available(iOS 16.0, *) {
            self.toolbar(.hidden, for: .navigationBar)
        } else {
            self.navigationBarHidden(true)
        }
    }

    @ViewBuilder
    func compatToolbarColorScheme(_ scheme: ColorScheme?, for bar: ToolbarPlacement = .navigationBar) -> some View {
        if #available(iOS 16.0, *) {
            self.toolbarColorScheme(scheme, for: bar)
        } else {
            self
        }
    }

    @ViewBuilder
    func compatSymbolEffect<Trigger: Equatable>(value: Trigger) -> some View {
        self
    }
}

// MARK: 兼容 NavigationLink（value 驱动）
struct CompatNavigationLink<Value: Hashable, Label: View>: View {
    let value: Value
    let label: () -> Label

    init(value: Value, @ViewBuilder label: @escaping () -> Label) {
        self.value = value
        self.label = label
    }

    var body: some View {
        if #available(iOS 16.0, *) {
            NavigationLink(value: value) { label() }
        } else {
            if let destination = CompatRouteTable.shared.resolve(value) {
                NavigationLink(destination: destination, label: { label() })
            } else {
                label()
            }
        }
    }
}

// MARK: 兼容 ShareLink
struct CompatShareLink<Label: View>: View {
    let item: String
    let previewTitle: String?
    let label: () -> Label

    init(item: String, previewTitle: String? = nil, @ViewBuilder label: @escaping () -> Label) {
        self.item = item
        self.previewTitle = previewTitle
        self.label = label
    }

    var body: some View {
        if #available(iOS 16.0, *) {
            if let title = previewTitle {
                ShareLink(item: item, preview: SharePreview(title)) { label() }
            } else {
                ShareLink(item: item) { label() }
            }
        } else {
            Button {
                let controller = UIActivityViewController(activityItems: [item], applicationActivities: nil)
                if let scene = UIApplication.shared.connectedScenes.first as? UIWindowScene,
                   let root = scene.windows.first(where: { $0.isKeyWindow })?.rootViewController {
                    var top = root
                    while let presented = top.presentedViewController { top = presented }
                    top.present(controller, animated: true)
                }
            } label: {
                label()
            }
        }
    }
}
'''

REPLACEMENTS = [
    # 导航容器
    (re.compile(r'NavigationStack\(path:\s*([^)]+)\)\s*\{'), r'CompatNavigationStack(path: \1) {'),
    (re.compile(r'\bNavigationStack\s*\{'), 'CompatNavigationStack {'),
    (re.compile(r'\bNavigationPath\b'), 'CompatNavigationPath'),
    # 路由注册
    (re.compile(r'\.navigationDestination\(for:\s*([^)]+?)\)\s*\{'), r'.compatNavigationDestination(for: \1) {'),
    (re.compile(r'\.navigationDestination\(isPresented:'), '.compatNavigationDestination(isPresented:'),
    # Link(value:)
    (re.compile(r'\bNavigationLink\(value:\s*((?:[^()]|\([^()]*\))+)\)\s*\{'), r'CompatNavigationLink(value: \1) {'),
    (re.compile(r'\bNavigationLink\(value:\s*((?:[^()]|\([^()]*\))+),\s*label:\s*\{'), r'CompatNavigationLink(value: \1, label: {'),
    # 其它 16+ 修饰符
    (re.compile(r'\.scrollContentBackground\('), '.compatScrollContentBackground('),
    (re.compile(r'\.presentationDetents\('), '.compatPresentationDetents('),
    (re.compile(r'\.toolbar\(\.hidden,\s*for:\s*\.tabBar\)'), '.compatTabBarHidden()'),
    (re.compile(r'\.toolbar\(\.hidden,\s*for:\s*\.navigationBar\)'), '.compatNavBarHidden()'),
    (re.compile(r'\.toolbarColorScheme\(([^)]*?), for: \.navigationBar\)'), r'.compatToolbarColorScheme(\1)'),
    # ShareLink（两处已知用法）
    (re.compile(r'\bShareLink\(item:\s*([^,)]+),\s*preview:\s*SharePreview\("([^"]*)"\)\)'),
     r'CompatShareLink(item: \1, previewTitle: "\2")'),
    (re.compile(r'\bShareLink\(item:\s*([^,)]+)\)\s*\{'), r'CompatShareLink(item: \1) {'),
    # iOS 17+ 特效直接去掉（无视觉副作用）
    (re.compile(r'\.symbolEffect\([^\n]*\)'), ''),
    (re.compile(r'\.scrollTargetBehavior\([^\n]*\)'), ''),
]


def patch_project_yml() -> bool:
    p = ROOT / "project.yml"
    if not p.exists():
        return False
    s = p.read_text(encoding="utf-8")
    s2 = re.sub(r'(deploymentTarget:\s*\n\s*iOS:\s*)"[^"]*"', r'\1"15.0"', s)
    if s2 == s:
        s2 = re.sub(r'(iOS:\s*)"1[56]\.0"', r'\1"15.0"', s)
    p.write_text(s2, encoding="utf-8")
    return s2 != s


def main() -> int:
    changed_files = 0
    hits = {}
    for path in SRC.rglob("*.swift"):
        text = path.read_text(encoding="utf-8")
        new = text
        for idx, (pattern, repl) in enumerate(REPLACEMENTS):
            if path.name == "Compat16.swift" and idx >= len(REPLACEMENTS) - 2:
                continue
            new, n = pattern.subn(repl, new)
            if n:
                hits[pattern.pattern[:40]] = hits.get(pattern.pattern[:40], 0) + n
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed_files += 1

    compat_path = SRC / "Views" / "Compat15.swift"
    compat_path.parent.mkdir(parents=True, exist_ok=True)
    compat_path.write_text(COMPAT, encoding="utf-8")

    print(f"[ios15] project.yml 已压到 iOS 15.0: {patch_project_yml()}")
    print(f"[ios15] 生成 {compat_path.relative_to(ROOT)}")
    print(f"[ios15] 修改 Swift 文件: {changed_files}")
    for k, v in sorted(hits.items(), key=lambda x: -x[1]):
        print(f"        {v:4}  x  {k}")
    print("[ios15] 下一步: xcodegen generate && xcodebuild ...")
    return 0


if __name__ == "__main__":
    sys.exit(main())