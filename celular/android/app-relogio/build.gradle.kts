plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "br.atlas.assistente.relogio"
    compileSdk = 35

    defaultConfig {
        // mesmo applicationId do celular: o Data Layer só conversa entre apps iguais
        applicationId = "br.atlas.assistente"
        minSdk = 30
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
    }
    // os ícones dos protocolos são os mesmos no relógio e no celular (celular/android/comum)
    sourceSets["main"].res.srcDir("../comum/res")
    testOptions {
        // prints das telas (Robolectric desenhando de verdade): ./gradlew :app-relogio:testDebugUnitTest
        unitTests.isIncludeAndroidResources = true
    }
    lint {
        checkReleaseBuilds = false
        abortOnError = false
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.09.00")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.wear.compose:compose-material:1.4.0")
    implementation("androidx.wear.compose:compose-foundation:1.4.0")
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("com.google.android.gms:play-services-wearable:18.2.0")
    // tile "Atlas" com os 5 protocolos
    implementation("androidx.wear.tiles:tiles:1.4.1")
    implementation("androidx.wear.protolayout:protolayout:1.2.1")
    implementation("androidx.wear.protolayout:protolayout-material:1.2.1")
    implementation("androidx.concurrent:concurrent-futures:1.2.0")
    implementation("com.google.guava:listenablefuture:1.0")
    // complicação "Atlas" para o mostrador padrão da Samsung (rostinho; toque abre já ouvindo)
    implementation("androidx.wear.watchface:watchface-complications-data-source-ktx:1.2.1")
    // no debug o tiles-renderer traz a guava inteira (e a listenablefuture vira "vazia"):
    // compila contra a guava; em tempo de execução a classe vem de uma ou da outra
    compileOnly("com.google.guava:guava:33.2.1-jre")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.14.1")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.9.0")
    // o renderer do tile só serve para o print do tile no teste; precisa estar no debug para
    // o Robolectric achar os recursos dele (não vai no release)
    debugImplementation("androidx.wear.tiles:tiles-renderer:1.4.1")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
