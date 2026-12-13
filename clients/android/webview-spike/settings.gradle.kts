// 独立工程：只做 WebView × tsnet 的可行性验证，不包含主 App 的 :app。
// 与主工程完全隔离（自己的 settings/build/gradle.properties），不共享 build 目录，
// 这样主代理在同一个 Android 工程上并行改代码时不会互相锁死。
pluginManagement {
    repositories {
        // 国内镜像优先（与主工程一致，见 clients/android/settings.gradle.kts 的注释）。
        maven("https://maven.aliyun.com/repository/gradle-plugin")
        maven("https://maven.aliyun.com/repository/google")
        maven("https://maven.aliyun.com/repository/public")
        google {
            content {
                includeGroupByRegex("com\\.android.*")
                includeGroupByRegex("com\\.google.*")
                includeGroupByRegex("androidx.*")
            }
        }
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        maven("https://maven.aliyun.com/repository/google")
        maven("https://maven.aliyun.com/repository/public")
        google()
        mavenCentral()
    }
}

rootProject.name = "webspike"

// 预编译的 gomobile AAR（内嵌 tsnet）以模块形式暴露；本模块只引用文件，不复制内容。
include(":tsnetlib")
