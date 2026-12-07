package br.atlas.assistente.celular

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import androidx.activity.ComponentActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.unit.dp
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * "Prints" da aba Protocolos do celular, desenhados de verdade pelo Robolectric. Saem em
 * celular/android/previews/. Rodar:  ./gradlew :app-celular:testDebugUnitTest --tests '*PrintsTest*'
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w380dp-h800dp-xhdpi")
class PrintsTest {
    @get:Rule
    val regra = createAndroidComposeRule<ComponentActivity>()

    private val pasta = File("../previews").apply { mkdirs() }

    private fun print(nome: String, conteudo: @Composable () -> Unit) {
        regra.mainClock.autoAdvance = false
        regra.setContent {
            MaterialTheme(colorScheme = darkColorScheme()) {
                Box(Modifier.fillMaxSize().background(Paleta.Fundo).padding(horizontal = 18.dp, vertical = 12.dp)) {
                    conteudo()
                }
            }
        }
        regra.mainClock.advanceTimeBy(2_500)
        shadowOf(Looper.getMainLooper()).idle()
        val raiz = regra.activity.window.decorView
        val bmp = Bitmap.createBitmap(raiz.width, raiz.height, Bitmap.Config.ARGB_8888)
        raiz.draw(Canvas(bmp))
        val arquivo = File(pasta, "$nome.png")
        arquivo.outputStream().use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        assertTrue(arquivo.length() > 1000)
    }

    @Test
    fun abaProtocolos() = print("celular_protocolos") {
        ListaProtocolos(ProtocolosEstado(), "feliz", {}, {})
    }

    @Test
    fun abaProtocolosRodando() = print("celular_protocolos_rodando_dormir") {
        ListaProtocolos(ProtocolosEstado(rodando = "dormir"), "pensando", {}, {})
    }
}
