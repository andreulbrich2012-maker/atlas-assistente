package br.atlas.assistente.relogio

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import androidx.wear.watchface.complications.data.ComplicationData
import androidx.wear.watchface.complications.data.ComplicationType
import androidx.wear.watchface.complications.data.MonochromaticImage
import androidx.wear.watchface.complications.data.MonochromaticImageComplicationData
import androidx.wear.watchface.complications.data.PlainComplicationText
import androidx.wear.watchface.complications.data.ShortTextComplicationData
import androidx.wear.watchface.complications.data.SmallImage
import androidx.wear.watchface.complications.data.SmallImageComplicationData
import androidx.wear.watchface.complications.data.SmallImageType
import androidx.wear.watchface.complications.datasource.ComplicationRequest
import androidx.wear.watchface.complications.datasource.SuspendingComplicationDataSourceService

/**
 * Complicação "Atlas" para o mostrador padrão da Samsung (editar mostrador → complicação →
 * Atlas): o rostinho da gotinha. Um toque abre a MainActivity, que já começa a ouvir com os
 * protocolos em arco. Não muda sozinha (UPDATE_PERIOD_SECONDS = 0): não acorda o relógio.
 *
 * Tipos: SMALL_IMAGE (gotinha colorida), MONOCHROMATIC_IMAGE (silhueta; no manifesto o nome
 * desse tipo é "ICON") e SHORT_TEXT ("Atlas" com a silhueta).
 */
class ComplicacaoAtlas : SuspendingComplicationDataSourceService() {
    override suspend fun onComplicationRequest(request: ComplicationRequest): ComplicationData? =
        dadosComplicacao(this, request.complicationType)

    override fun getPreviewData(type: ComplicationType): ComplicationData? = dadosComplicacao(this, type)
}

/** Os tipos que a complicação sabe montar (os mesmos do SUPPORTED_TYPES do manifesto). */
val TIPOS_COMPLICACAO = listOf(
    ComplicationType.SMALL_IMAGE,
    ComplicationType.MONOCHROMATIC_IMAGE,
    ComplicationType.SHORT_TEXT,
)

/** Toque na complicação → MainActivity (já escutando). */
fun toqueComplicacao(contexto: Context): PendingIntent =
    PendingIntent.getActivity(
        contexto, 0,
        Intent(contexto, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

fun dadosComplicacao(contexto: Context, tipo: ComplicationType): ComplicationData? {
    val descricao = PlainComplicationText.Builder("Atlas: toque para falar").build()
    val silhueta = MonochromaticImage.Builder(Icon.createWithResource(contexto, R.drawable.ic_notificacao)).build()
    val toque = toqueComplicacao(contexto)
    return when (tipo) {
        ComplicationType.SMALL_IMAGE -> SmallImageComplicationData.Builder(
            SmallImage.Builder(Icon.createWithResource(contexto, R.drawable.ic_gotinha), SmallImageType.ICON).build(),
            descricao,
        ).setTapAction(toque).build()

        ComplicationType.MONOCHROMATIC_IMAGE -> MonochromaticImageComplicationData.Builder(silhueta, descricao)
            .setTapAction(toque).build()

        ComplicationType.SHORT_TEXT -> ShortTextComplicationData.Builder(
            PlainComplicationText.Builder("Atlas").build(), descricao,
        ).setMonochromaticImage(silhueta).setTapAction(toque).build()

        else -> null
    }
}
