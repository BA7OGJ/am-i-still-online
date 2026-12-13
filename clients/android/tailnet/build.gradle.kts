// 内嵌 tailnet 的预编译 AAR 以「模块」形式暴露给 :app。
// 这样做的好处：AGP 支持 project 依赖，而 file-based 的 .aar 依赖在 AGP 8+ 上不可靠。
// AAR 本身由 clients/android/tailnet 用 gomobile bind 生成，不进版本库的构建流程 ——
// 想重新生成见 tailnet/SPIKE.md §7，需要 Go + NDK。
configurations.maybeCreate("default")
artifacts.add("default", file("dist/tailnet.aar"))
