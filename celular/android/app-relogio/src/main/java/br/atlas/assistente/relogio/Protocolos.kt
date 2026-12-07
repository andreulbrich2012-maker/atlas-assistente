package br.atlas.assistente.relogio

import android.content.Context
import android.util.Log
import androidx.annotation.DrawableRes
import androidx.compose.ui.graphics.Color
import com.google.android.gms.tasks.Tasks
import com.google.android.gms.wearable.Wearable
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/**
 * Os 5 protocolos de um toque (os mesmos do PC, celular/protocolos.py).
 * [icone] é o desenho próprio do protocolo (celular/android/comum/res/drawable, o mesmo no
 * celular); [humor] é a cara que o rostinho faz na confirmação ("vai mesmo?").
 */
data class ProtocoloAtlas(
    val nome: String,
    val titulo: String,
    val curto: String,      // cabe embaixo do botão redondo
    @DrawableRes val icone: Int,
    val cor: Color,
    val humor: String,
)

val PROTOCOLOS = listOf(
    ProtocoloAtlas("cheguei", "Cheguei em casa", "Cheguei", R.drawable.ic_protocolo_cheguei, Color(0xFF8CDCA0), "muito_feliz"),
    ProtocoloAtlas("sair", "Sair de casa", "Sair", R.drawable.ic_protocolo_sair, Color(0xFFFFB040), "piscadinha"),
    ProtocoloAtlas("dormir", "Dormir", "Dormir", R.drawable.ic_protocolo_dormir, Color(0xFFAAB4FF), "dormindo"),
    ProtocoloAtlas("festa", "Modo festa", "Festa", R.drawable.ic_protocolo_festa, Color(0xFFFFB6D5), "feliz"),
    ProtocoloAtlas("ultron", "Modo Ultron", "Ultron", R.drawable.ic_protocolo_ultron, Color(0xFFFF8A8A), "bravo"),
)

fun protocolo(nome: String?): ProtocoloAtlas? = PROTOCOLOS.firstOrNull { it.nome == nome }

private const val TAG = "AtlasProtocolos"

/** Manda o protocolo ao celular (que chama o PC); a resposta volta em /atlas/protocolo/resultado. */
suspend fun enviarProtocolo(contexto: Context, nome: String) = withContext(Dispatchers.IO) {
    val no = Celular.acharCelular(contexto)
        ?: throw ErroPonte("Não achei o celular. Ele está perto e com o Bluetooth ligado?")
    try {
        val dados = JSONObject().put("nome", nome).toString().toByteArray()
        Tasks.await(
            Wearable.getMessageClient(contexto).sendMessage(no, Caminhos.PROTOCOLO, dados),
            10, TimeUnit.SECONDS,
        )
    } catch (e: Exception) {
        Log.w(TAG, "falha ao mandar o protocolo", e)
        throw ErroPonte("Não consegui falar com o celular. Tente de novo.")
    }
}
