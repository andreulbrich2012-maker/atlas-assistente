// Projeto Android do Atlas: app do celular (Galaxy A22) e app do relógio (Galaxy Watch 7).
// Os dois usam o MESMO applicationId e a mesma chave de debug: o Wearable Data Layer exige isso.
plugins {
    id("com.android.application") version "8.7.3" apply false
    id("org.jetbrains.kotlin.android") version "2.0.21" apply false
    id("org.jetbrains.kotlin.plugin.compose") version "2.0.21" apply false
}
