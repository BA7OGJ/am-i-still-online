import java.nio.charset.Charset

plugins {
    alias(libs.plugins.android.application)
}

/**
 * 自检：中文路径 + Windows ANSI 编码。
 *
 * 机制（已用最小实验确认，不是推测）：Gradle 把超长命令行写成 `@argfile` 再交给
 * java 启动器，**启动器按系统 ANSI 代码页解码它**（本机 CP936 = GBK），而 Gradle
 * 用 daemon 的默认字符集写它（JDK 18+ 默认 UTF-8）。两者不一致时，classpath 里的
 * 中文路径会变成乱码，单元测试于是连 JUnit 自己都加载不到，报一片
 * `ClassNotFoundException`——看起来像代码坏了，实际上只是编码错位。
 *
 * `gradle.properties` 因此把 daemon 字符集固定成 GBK；这里在配置期报警，
 * 防止那一行被误删后又要重新查一遍。
 */
run {
    val projectPathHasNonAscii = rootDir.absolutePath.any { it.code > 127 }
    val daemonEncoding = Charset.defaultCharset().name()
    val platformEncoding = System.getProperty("sun.jnu.encoding")
    if (projectPathHasNonAscii && platformEncoding != null &&
        !daemonEncoding.equals(platformEncoding, ignoreCase = true)
    ) {
        logger.warn(
            "[presence] 工程路径含非 ASCII 字符，但 Gradle daemon 默认字符集($daemonEncoding) " +
                "与系统编码($platformEncoding) 不一致：单元测试会因 @argfile 解码错误报 " +
                "ClassNotFoundException。请在 gradle.properties 里设置 " +
                "org.gradle.jvmargs=-Dfile.encoding=$platformEncoding，然后 gradlew --stop 重启 daemon。"
        )
    }
}

android {
    namespace = "com.ciallo.status_online"
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        applicationId = "com.ciallo.status_online"
        minSdk = 36
        targetSdk = 37
        versionCode = 1
        versionName = "1.0"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    buildTypes {
        release {
            optimization {
                enable = true
                packageScope = setOf("androidx.**", "kotlin.**", "kotlinx.**")
            }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
        // 显式钉住源码编码：daemon 的默认字符集被固定成 GBK 了，Java 源文件不能跟着它走，
        // 否则中文注释与字符串字面量会被按 GBK 解码而变乱码。
        encoding = "UTF-8"
    }
}

dependencies {
    implementation(libs.androidx.appcompat)
    implementation(libs.androidx.core.ktx)
    implementation(libs.material)
    // 内嵌浏览器用 ProxyController 把 WebView 的出口指到 tsnet 回环代理（实测无需额外权限）。
    implementation(libs.androidx.webkit)
    // 内嵌 tailnet：只在用户于设置里启用后才会加载（类首次触碰时才加载 .so）。
    implementation(project(":tailnet"))
    testImplementation(libs.junit)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.junit)
}


