package br.atlas.assistente.relogio

import android.content.Context
import androidx.concurrent.futures.CallbackToFutureAdapter
import androidx.compose.ui.graphics.toArgb
import androidx.wear.protolayout.ActionBuilders
import androidx.wear.protolayout.ColorBuilders.argb
import androidx.wear.protolayout.DimensionBuilders.dp
import androidx.wear.protolayout.DeviceParametersBuilders.DeviceParameters
import androidx.wear.protolayout.LayoutElementBuilders
import androidx.wear.protolayout.ModifiersBuilders
import androidx.wear.protolayout.ResourceBuilders
import androidx.wear.protolayout.TimelineBuilders
import androidx.wear.protolayout.material.Button
import androidx.wear.protolayout.material.ButtonColors
import androidx.wear.protolayout.material.Colors
import androidx.wear.protolayout.material.Text
import androidx.wear.protolayout.material.Typography
import androidx.wear.protolayout.material.layouts.MultiButtonLayout
import androidx.wear.protolayout.material.layouts.PrimaryLayout
import androidx.wear.tiles.RequestBuilders
import androidx.wear.tiles.TileBuilders
import androidx.wear.tiles.TileService
import com.google.common.util.concurrent.ListenableFuture

private const val VERSAO_RECURSOS = "2"      // 2: ícones próprios dos protocolos

/**
 * Tile "Atlas": desliza do mostrador e tem os 5 protocolos em botões redondos (com os ícones
 * próprios de cada um). Um toque abre
 * a tela de Protocolos já na confirmação daquele protocolo (o tile não fala com o celular
 * sozinho: a confirmação e o resultado ficam na tela, com o rostinho).
 */
class TileAtlas : TileService() {
    override fun onTileRequest(pedido: RequestBuilders.TileRequest): ListenableFuture<TileBuilders.Tile> =
        pronto(
            TileBuilders.Tile.Builder()
                .setResourcesVersion(VERSAO_RECURSOS)
                .setFreshnessIntervalMillis(0)      // não muda sozinho: nada de acordar o relógio
                .setTileTimeline(
                    TimelineBuilders.Timeline.fromLayoutElement(layoutTile(this, pedido.deviceConfiguration))
                )
                .build()
        )

    @Deprecated("A API nova de recursos ainda não é necessária.")
    override fun onTileResourcesRequest(
        pedido: RequestBuilders.ResourcesRequest,
    ): ListenableFuture<ResourceBuilders.Resources> = pronto(recursosTile())
}

/** Os ícones dos protocolos (os mesmos VectorDrawables da tela e do celular). */
fun recursosTile(): ResourceBuilders.Resources {
    val r = ResourceBuilders.Resources.Builder().setVersion(VERSAO_RECURSOS)
    for (p in PROTOCOLOS) {
        r.addIdToImageMapping(
            idIcone(p),
            ResourceBuilders.ImageResource.Builder()
                .setAndroidResourceByResId(
                    ResourceBuilders.AndroidImageResourceByResId.Builder().setResourceId(p.icone).build()
                )
                .build(),
        )
    }
    return r.build()
}

private fun idIcone(p: ProtocoloAtlas) = "icone_${p.nome}"

private fun <T> pronto(valor: T): ListenableFuture<T> =
    CallbackToFutureAdapter.getFuture { it.set(valor); "tile-atlas" }

private fun abrirProtocolo(contexto: Context, nome: String): ModifiersBuilders.Clickable =
    ModifiersBuilders.Clickable.Builder()
        .setId(nome)
        .setOnClick(
            ActionBuilders.LaunchAction.Builder()
                .setAndroidActivity(
                    ActionBuilders.AndroidActivity.Builder()
                        .setPackageName(contexto.packageName)
                        .setClassName(ProtocolosActivity::class.java.name)
                        .addKeyToExtraMapping(
                            ProtocolosActivity.EXTRA_PROTOCOLO,
                            ActionBuilders.AndroidStringExtra.Builder().setValue(nome).build(),
                        )
                        .build()
                )
                .build()
        )
        .build()

/** O layout do tile (separado para dar para testar/pré-visualizar). */
fun layoutTile(contexto: Context, dispositivo: DeviceParameters): LayoutElementBuilders.LayoutElement {
    val cores = Colors(Paleta.Rosa.toArgb(), Paleta.Escuro.toArgb(), Paleta.Cartao.toArgb(), Paleta.Texto.toArgb())
    val botoes = MultiButtonLayout.Builder()
        .setFiveButtonDistribution(MultiButtonLayout.FIVE_BUTTON_DISTRIBUTION_TOP_HEAVY)
    for (p in PROTOCOLOS) {
        botoes.addButtonContent(
            Button.Builder(contexto, abrirProtocolo(contexto, p.nome))
                .setCustomContent(
                    LayoutElementBuilders.Image.Builder()
                        .setResourceId(idIcone(p))
                        .setWidth(dp(34f))
                        .setHeight(dp(34f))
                        .build()
                )
                .setContentDescription(p.titulo)
                .setButtonColors(
                    ButtonColors(argb(p.cor.copy(alpha = 0.18f).compositeOver(Paleta.Fundo)), argb(Paleta.Texto.toArgb()))
                )
                .build()
        )
    }
    return PrimaryLayout.Builder(dispositivo)
        .setResponsiveContentInsetEnabled(true)
        .setPrimaryLabelTextContent(
            Text.Builder(contexto, "Atlas")
                .setTypography(Typography.TYPOGRAPHY_CAPTION1)
                .setColor(argb(cores.primary))
                .build()
        )
        .setContent(botoes.build())
        .build()
}

private fun androidx.compose.ui.graphics.Color.compositeOver(fundo: androidx.compose.ui.graphics.Color): Int {
    val a = alpha
    fun canal(c: Float, f: Float) = c * a + f * (1 - a)
    return androidx.compose.ui.graphics.Color(
        canal(red, fundo.red), canal(green, fundo.green), canal(blue, fundo.blue), 1f,
    ).toArgb()
}
