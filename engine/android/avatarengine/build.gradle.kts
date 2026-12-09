// The engine as an Android library (AAR): the libraries of engine/scripts/build-android.sh --libs and their Kotlin
// bindings, published to a Maven repository by engine/scripts/release.sh as com.aiz.tokki:avatar-engine:<version>.
plugins {
    id("com.android.library")
    id("org.jetbrains.kotlin.android")
    `maven-publish`
}

android {
    namespace = "com.aiz.tokki.avatarengine"
    compileSdk = 34
    defaultConfig {
        minSdk = 24
        consumerProguardFiles("consumer-rules.pro")
    }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
    publishing { singleVariant("release") }
}

dependencies {
    api("net.java.dev.jna:jna:5.15.0@aar")
}

publishing {
    publications {
        register<MavenPublication>("release") {
            groupId = "com.aiz.tokki"
            artifactId = "avatar-engine"
            version = providers.gradleProperty("engineVersion").orNull ?: "0.0.0-local"
            afterEvaluate { from(components["release"]) }
        }
    }
    repositories {
        maven {
            name = "release"
            url = uri(providers.gradleProperty("releaseRepo").orNull ?: layout.buildDirectory.dir("repo").get().asFile.path)
        }
    }
}
