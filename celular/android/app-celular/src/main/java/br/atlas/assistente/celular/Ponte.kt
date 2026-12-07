package br.atlas.assistente.celular

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import com.google.android.gms.tasks.Tasks
import com.google.android.gms.wearable.CapabilityClient
import com.google.android.gms.wearable.ChannelClient
import com.google.android.gms.wearable.MessageEvent
import com.google.android.gms.wearable.Wearable
import com.google.android.gms.wearable.WearableListenerService
import org.json.JSONObject
import java.io.File
import java.util.concurrent.TimeUnit

private const val TAG = "AtlasPonte"

/**
 * Ponte com o relógio (Wearable Data Layer, por Bluetooth):
 * o relógio abre um canal em /atlas/audio e manda o m4a gravado; o celular manda ao PC
 * (/api/falar) e devolve ao relógio o texto da resposta e o humor.
 *
 * Os métodos do WearableListenerService rodam numa thread de fundo, então dá para esperar a rede aqui.
 */
class ServicoPonte : WearableListenerService() {

    /** Botão de protocolo no relógio (tela, tile ou mostrador) → PC → resultado de volta. */
    override fun onMessageReceived(m: MessageEvent) {
        if (m.path != Caminhos.PROTOCOLO) return
        val no = m.sourceNodeId
        val nome = try {
            JSONObject(String(m.data, Charsets.UTF_8)).optString("nome", "")
        } catch (e: Exception) {
            ""
        }
        val r = try {
            atlas.api.protocolo(nome)
        } catch (e: AtlasErro) {
            ResultadoProtocolo(nome, false, e.message ?: "Deu um problema.", "triste")
        } catch (e: Exception) {
            Log.w(TAG, "falha no protocolo", e)
            ResultadoProtocolo(nome, false, "O celular não conseguiu falar com o PC.", "triste")
        }
        val json = JSONObject()
            .put("nome", r.nome)
            .put("ok", r.ok)
            .put("mensagem", r.mensagem)
            .put("humor", r.humor)
            .toString()
        Relogio.mandar(this, no, Caminhos.RESULTADO_PROTOCOLO, json.toByteArray())
    }

    override fun onChannelOpened(canal: ChannelClient.Channel) {
        if (canal.path != Caminhos.AUDIO) return
        val no = canal.nodeId
        val cc = Wearable.getChannelClient(this)
        Relogio.mandar(this, no, Caminhos.RECEBIDO, ByteArray(0))
        try {
            val bytes = Tasks.await(cc.getInputStream(canal), 15, TimeUnit.SECONDS)
                .use { it.readBytes() }
            try {
                cc.close(canal)
            } catch (_: Exception) {
            }
            if (bytes.size < 300) {
                Relogio.mandarErro(this, no, "O áudio não chegou inteiro. Tente de novo.")
                return
            }
            val arquivo = File(cacheDir, "relogio.m4a").apply { writeBytes(bytes) }
            val r = atlas.api.falar(arquivo)
            val json = JSONObject()
                .put("ouvido", r.ouvido)
                .put("resposta", r.resposta)
                .put("humor", r.humor)
                .toString()
            Relogio.mandar(this, no, Caminhos.RESPOSTA, json.toByteArray())
            Novidades.conversaDoRelogio(r)
        } catch (e: AtlasErro) {
            Relogio.mandarErro(this, no, e.message ?: "Deu um problema.")
        } catch (e: Exception) {
            Log.w(TAG, "falha na ponte", e)
            Relogio.mandarErro(this, no, "O celular não conseguiu receber o áudio. Tente de novo.")
        }
    }
}

/** Mandar coisas do celular para o relógio. Bloqueia: use fora da thread principal. */
object Relogio {
    fun mandar(contexto: Context, no: String, caminho: String, dados: ByteArray) {
        try {
            Tasks.await(Wearable.getMessageClient(contexto).sendMessage(no, caminho, dados), 10, TimeUnit.SECONDS)
        } catch (e: Exception) {
            Log.w(TAG, "não mandei $caminho ao relógio", e)
        }
    }

    fun mandarErro(contexto: Context, no: String, texto: String) {
        mandar(contexto, no, Caminhos.ERRO, JSONObject().put("texto", texto).toString().toByteArray())
    }

    /** Aviso do PC → todos os relógios com o app do Atlas por perto. */
    fun mandarAviso(contexto: Context, texto: String) {
        val nos = try {
            val info = Tasks.await(
                Wearable.getCapabilityClient(contexto)
                    .getCapability(Caminhos.CAPACIDADE_RELOGIO, CapabilityClient.FILTER_REACHABLE),
                5, TimeUnit.SECONDS,
            )
            info.nodes.map { it.id }.ifEmpty {
                Tasks.await(Wearable.getNodeClient(contexto).connectedNodes, 5, TimeUnit.SECONDS).map { it.id }
            }
        } catch (e: Exception) {
            emptyList()
        }
        val dados = JSONObject().put("texto", texto).toString().toByteArray()
        for (no in nos) mandar(contexto, no, Caminhos.AVISO, dados)
    }
}

/** Liga de novo o serviço de avisos depois de reiniciar o celular (se o usuário deixou ligado). */
class AoLigar : BroadcastReceiver() {
    override fun onReceive(contexto: Context, intent: Intent) {
        val g = contexto.atlas.guardado
        if (g.avisosLigados && !g.token.isNullOrBlank()) {
            try {
                ServicoEventos.ligar(contexto)
            } catch (e: Exception) {
                Log.w(TAG, "não liguei o serviço de avisos", e)
            }
        }
    }
}
