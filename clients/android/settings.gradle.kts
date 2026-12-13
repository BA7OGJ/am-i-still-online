pluginManagement {
    repositories {
        // 国内镜像优先。2026-12-13 的 Studio sync 卡死在 plugins.gradle.org（104.16.73.101）
        // 上不停下载 *-sources.jar，连接 ESTABLISHED 但零字节、十分钟不前进。
        // aliyun 代理了 Maven Central / Google Maven / Gradle Plugin Portal，本地 RT 约 0.1-0.2s。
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
plugins {
    id("org.gradle.toolchains.foojay-resolver-convention") version "1.0.0"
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

rootProject.name = "森林status_demo"
include(":app")
// 预编译的 gomobile AAR（内嵌 tsnet），见 tailnet/SPIKE.md。
include(":tailnet")

