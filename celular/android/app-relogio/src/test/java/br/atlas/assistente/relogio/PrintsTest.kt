package br.atlas.assistente.relogio

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.os.Looper
import android.view.View
import android.widget.FrameLayout
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.wear.compose.material.Text
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.core.app.ApplicationProvider
import androidx.wear.compose.material.MaterialTheme
import androidx.wear.protolayout.DeviceParametersBuilders
import androidx.wear.protolayout.LayoutElementBuilders
import androidx.wear.tiles.renderer.TileRenderer
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * "Prints" das telas novas do relógio, desenhadas de verdade pelo Robolectric (sem aparelho).
 * Saem em celular/android/previews/. Rodar:  ./gradlew :app-relogio:testDebugUnitTest
 * Tela redonda de 227 dp (o tamanho de referência do Wear OS), xhdpi = 454 px.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w227dp-h227dp-round-xhdpi")
class PrintsTest {
    @get:Rule
    val regra = createAndroidComposeRule<ComponentActivity>()

    private val pasta = File("../previews").apply { mkdirs() }

    private fun salvar(nome: String, bitmap: Bitmap, redondo: Boolean = true) {
        val final = if (!redondo) bitmap else Bitmap.createBitmap(bitmap.width, bitmap.height, Bitmap.Config.ARGB_8888).also {
            val c = Canvas(it)
            val p = Paint(Paint.ANTI_ALIAS_FLAG)
            c.drawCircle(bitmap.width / 2f, bitmap.height / 2f, minOf(bitmap.width, bitmap.height) / 2f, p)
            p.xfermode = PorterDuffXfermode(PorterDuff.Mode.SRC_IN)
            c.drawBitmap(bitmap, 0f, 0f, p)
        }
        val arquivo = File(pasta, "$nome.png")
        arquivo.outputStream().use { final.compress(Bitmap.CompressFormat.PNG, 100, it) }
        assertTrue(arquivo.length() > 1000)
    }

    private fun print(nome: String, redondo: Boolean = true, conteudo: @Composable () -> Unit) {
        regra.mainClock.autoAdvance = false
        regra.setContent { MaterialTheme { conteudo() } }
        regra.mainClock.advanceTimeBy(2_500)       // o rostinho termina de "boiar" para a cara nova
        shadowOf(Looper.getMainLooper()).idle()
        val raiz = regra.activity.window.decorView
        val bmp = Bitmap.createBitmap(raiz.width, raiz.height, Bitmap.Config.ARGB_8888)
        raiz.draw(Canvas(bmp))
        salvar(nome, bmp, redondo)
    }

    @Test
    fun protocolosLista() = print("relogio_protocolos") {
        TelaProtocolos(PassoProtocolo.Lista, {}, {}, {})
    }

    @Test
    fun protocolosConfirmando() = print("relogio_protocolos_confirmar_dormir") {
        TelaProtocolos(PassoProtocolo.Confirmando(protocolo("dormir")!!), {}, {}, {})
    }

    @Test
    fun protocolosEnviando() = print("relogio_protocolos_enviando") {
        TelaProtocolos(PassoProtocolo.Enviando(protocolo("sair")!!), {}, {}, {})
    }

    @Test
    fun protocolosFeito() = print("relogio_protocolos_feito_cheguei") {
        TelaProtocolos(
            PassoProtocolo.Feito(protocolo("cheguei"), true, "Bem-vindo de volta! Olha o PC.", "muito_feliz"),
            {}, {}, {},
        )
    }

    @Test
    fun protocolosErro() = print("relogio_protocolos_festa_nao_pronto") {
        TelaProtocolos(
            PassoProtocolo.Feito(protocolo("festa"), false, "O modo festa ainda não está pronto.", "envergonhado"),
            {}, {}, {},
        )
    }

    @Test
    fun abriuOuvindo() = print("relogio_abriu_ouvindo") {
        TelaRelogio(Tela.Ouvindo, 0.35f, {})
    }

    @Test
    fun rostinhoParado() = print("relogio_rostinho_parado") {
        TelaRelogio(Tela.Parado, 0f, {})
    }

    @Test
    fun respostaSemArco() = print("relogio_resposta") {
        TelaRelogio(Tela.Resposta("Pronto! Liguei a luz da sala.", "feliz", "liga a luz da sala"), 0f, {})
    }

    /** Os 5 ícones grandes (para conferir o desenho) e do tamanho de verdade nos botões. */
    @Test
    @Config(qualifiers = "w340dp-h200dp-xhdpi")
    fun icones() = print("icones_protocolos", redondo = false) {
        Column(
            Modifier.fillMaxSize().background(Paleta.Fundo).padding(10.dp),
            verticalArrangement = Arrangement.SpaceEvenly,
        ) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceEvenly) {
                for (p in PROTOCOLOS) Image(painterResource(p.icone), p.titulo, Modifier.size(60.dp))
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceEvenly) {
                for (p in PROTOCOLOS) BolaProtocolo(p, Modifier.size(42.dp))
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceEvenly) {
                for (p in PROTOCOLOS) Image(painterResource(p.icone), p.titulo, Modifier.size(24.dp))
            }
        }
    }

    /** Como a complicação fica num mostrador escuro: SMALL_IMAGE, ICON (silhueta) e SHORT_TEXT. */
    @Test
    fun complicacao() = print("relogio_complicacao") {
        Box(Modifier.fillMaxSize().background(Color.Black), contentAlignment = Alignment.Center) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text("10:09", color = Color.White, fontSize = 46.sp)
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(48.dp).clip(CircleShape).background(Color(0xFF202024)), contentAlignment = Alignment.Center) {
                        Image(painterResource(R.drawable.ic_gotinha), null, Modifier.size(34.dp))
                    }
                    Box(Modifier.size(48.dp).clip(CircleShape).background(Color(0xFF202024)), contentAlignment = Alignment.Center) {
                        Image(painterResource(R.drawable.ic_notificacao), null, Modifier.size(26.dp),
                            colorFilter = ColorFilter.tint(Color(0xFF9FD3FF)))
                    }
                    Column(
                        Modifier.size(48.dp).clip(CircleShape).background(Color(0xFF202024)),
                        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center,
                    ) {
                        Image(painterResource(R.drawable.ic_notificacao), null, Modifier.size(18.dp),
                            colorFilter = ColorFilter.tint(Color.White))
                        Text("Atlas", color = Color.White, fontSize = 10.sp)
                    }
                }
            }
        }
    }

    @Test
    fun tile() {
        val ctx = ApplicationProvider.getApplicationContext<Context>()
        val dispositivo = DeviceParametersBuilders.DeviceParameters.Builder()
            .setScreenWidthDp(227).setScreenHeightDp(227).setScreenDensity(2f)
            .setScreenShape(DeviceParametersBuilders.SCREEN_SHAPE_ROUND)
            .setDevicePlatform(DeviceParametersBuilders.DEVICE_PLATFORM_WEAR_OS)
            .build()
        val layout = LayoutElementBuilders.Layout.Builder().setRoot(layoutTile(ctx, dispositivo)).build()
        val pai = FrameLayout(ctx)
        val renderer = TileRenderer(ctx, { it.run() }, {})
        val futuro = renderer.inflateAsync(layout, recursosTile(), pai)
        shadowOf(Looper.getMainLooper()).idle()
        futuro.get(5, TimeUnit.SECONDS)
        val px = 454
        pai.measure(View.MeasureSpec.makeMeasureSpec(px, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(px, View.MeasureSpec.EXACTLY))
        pai.layout(0, 0, px, px)
        val bmp = Bitmap.createBitmap(px, px, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        c.drawColor(android.graphics.Color.BLACK)
        pai.draw(c)
        salvar("relogio_tile_atlas", bmp)
    }
}
