package br.atlas.assistente.relogio

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import androidx.test.core.app.ApplicationProvider
import androidx.wear.watchface.complications.data.ComplicationType
import androidx.wear.watchface.complications.data.MonochromaticImageComplicationData
import androidx.wear.watchface.complications.data.ShortTextComplicationData
import androidx.wear.watchface.complications.data.SmallImageComplicationData
import androidx.wear.watchface.complications.data.SmallImageType
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** A complicação "Atlas": tipos certos, rostinho certo e o toque abrindo a MainActivity. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class ComplicacaoTest {
    private val ctx = ApplicationProvider.getApplicationContext<Context>()

    private fun abreMainActivity(dados: androidx.wear.watchface.complications.data.ComplicationData) {
        assertNotNull(dados.tapAction)
        val toque = dados.tapAction!!
        val intent = shadowOf(toque).savedIntent
        assertEquals(ComponentName(ctx, MainActivity::class.java), intent.component)
        assertTrue(shadowOf(toque).isActivityIntent)
        // nada de extras: a MainActivity sem aviso/resposta começa a ouvir
        assertNull(intent.getStringExtra(MainActivity.EXTRA_AVISO))
        assertNull(intent.getStringExtra(MainActivity.EXTRA_RESPOSTA))
    }

    @Test
    fun smallImageEhAGotinhaColorida() {
        val d = dadosComplicacao(ctx, ComplicationType.SMALL_IMAGE) as SmallImageComplicationData
        assertEquals(R.drawable.ic_gotinha, d.smallImage.image.resId)
        assertEquals(SmallImageType.ICON, d.smallImage.type)
        abreMainActivity(d)
    }

    @Test
    fun monochromaticEhASilhueta() {
        val d = dadosComplicacao(ctx, ComplicationType.MONOCHROMATIC_IMAGE) as MonochromaticImageComplicationData
        assertEquals(R.drawable.ic_notificacao, d.monochromaticImage.image.resId)
        abreMainActivity(d)
    }

    @Test
    fun shortTextDizAtlas() {
        val d = dadosComplicacao(ctx, ComplicationType.SHORT_TEXT) as ShortTextComplicationData
        assertEquals("Atlas", d.text.getTextAt(ctx.resources, java.time.Instant.now()).toString())
        assertEquals(R.drawable.ic_notificacao, d.monochromaticImage!!.image.resId)
        abreMainActivity(d)
    }

    @Test
    fun tiposQueNaoSabeVoltamNulo() {
        assertNull(dadosComplicacao(ctx, ComplicationType.LONG_TEXT))
        assertNull(dadosComplicacao(ctx, ComplicationType.RANGED_VALUE))
    }

    @Test
    fun previewDoServicoTemTodosOsTipos() {
        val servico = Robolectric.setupService(ComplicacaoAtlas::class.java)
        for (tipo in TIPOS_COMPLICACAO) {
            val d = servico.getPreviewData(tipo)
            assertNotNull("sem preview para $tipo", d)
            assertEquals(tipo, d!!.type)
        }
    }

    @Test
    fun manifestoDeclaraAComplicacao() {
        val pm = ctx.packageManager
        val achados = pm.queryIntentServices(
            Intent("android.support.wearable.complications.ACTION_COMPLICATION_UPDATE_REQUEST")
                .setPackage(ctx.packageName),
            PackageManager.GET_META_DATA,
        )
        val servico = achados.single { it.serviceInfo.name == ComplicacaoAtlas::class.java.name }.serviceInfo
        assertEquals("com.google.android.wearable.permission.BIND_COMPLICATION_PROVIDER", servico.permission)
        assertTrue(servico.exported)
        val tipos = servico.metaData.getString("android.support.wearable.complications.SUPPORTED_TYPES")!!
            .split(',').map { it.trim() }.toSet()
        // "ICON" é como o manifesto chama o MONOCHROMATIC_IMAGE
        assertEquals(setOf("SMALL_IMAGE", "ICON", "SHORT_TEXT"), tipos)
        assertEquals(0, servico.metaData.getInt("android.support.wearable.complications.UPDATE_PERIOD_SECONDS"))
    }
}
