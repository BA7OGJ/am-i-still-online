// webspike：单模块（根工程即 app）。
// 目的：回答"WebView 能否把出口接到进程内 tsnet"，不是要发布的产品代码。
plugins {
    id("com.android.application") version "9.5.3"
}

android {
    namespace = "com.presence.webspike"

    // AGP 9 的新 DSL（与主工程一致）。
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        applicationId = "com.presence.webspike"
        minSdk = 36
        targetSdk = 37
        versionCode = 1
        versionName = "1.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
        // daemon 默认字符集被钉成 GBK（中文路径的 @argfile 兼容），源码必须显式 UTF-8。
        encoding = "UTF-8"
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
        }
        release {
            isMinifyEnabled = false
        }
    }

    // AAR 里的 libgojni.so 是 gomobile 产物，未做 16KB 页对齐；
    // 用 legacy packaging（解压到 /data/app/lib）绕开 zipalign 对齐要求。
    packaging {
        jniLibs {
            useLegacyPackaging = true
        }
    }
}

dependencies {
    // 进程内 tsnet + 回环 HTTP 代理（com.presence.tailnet.Tailnet）。
    implementation(project(":tsnetlib"))
    // ProxyController（问题 1 的核心 API）。
    implementation("androidx.webkit:webkit:1.14.0")
}
