// 只做一件事：把 clients/android/tailnet/dist/tailnet.aar 作为一个 project 依赖暴露出去。
// （AGP 9 上 file-based .aar 依赖不可靠，主工程也是用同样的 "default" artifacts 手法。）
// 注意：这里只读，不修改也不复制 AAR；所有构建产物落回本工程。
configurations.maybeCreate("default")
artifacts.add("default", file("../../tailnet/dist/tailnet.aar"))
