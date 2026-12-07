package br.atlas.assistente.relogio

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import com.google.android.gms.tasks.Tasks
import com.google.android.gms.wearable.CapabilityClient
import com.google.android.gms.wearable.MessageEvent
import com.google.android.gms.wearable.Wearable
import com.google.android.gms.wearable.WearableListenerService
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.util.concurrent.TimeUnit

private const val TAG = "AtlasRelogio"

/** Caminhos do Data Layer (iguais no app do celular). */
object Caminhos {
    const val AUDIO = "/atlas/audio"
    const val RECEBIDO = "/atlas/recebido"
    const val RESPOSTA = "/atlas/resposta"
    const val ERRO = "/atlas/erro"
    const val AVISO = "/atlas/aviso"
    const val PROTOCOLO = "/atlas/protocolo"
    const val RESULTADO_PROTOCOLO = "/atlas/protocolo/resultado"
    const val CAPACIDADE_CELULAR = "atlas_celular"
}

sealed interface Evento {
    data object Recebido : Evento
    data class Resposta(val ouvido: String, val resposta: String, val humor: String) : Evento
    data class Erro(val texto: String) : Evento
    data class Aviso(val texto: String) : Evento
    data class Protocolo(val nome: String, val ok: Boolean, val mensagem: String, val humor: String) : Evento
}

/** O que chega do celular, para a tela (se estiver aberta). */
object Eventos {
    @Volatile var telaAberta = false
    @Volatile var protocolosAberta = false
    private val _fluxo = MutableSharedFlow<Evento>(extraBufferCapacity = 8)
    val fluxo: SharedFlow<Evento> = _fluxo
    fun publicar(e: Evento) {
        _fluxo.tryEmit(e)
    }
}

class ErroPonte(mensagem: String) : Exception(mensagem)

/** Mandar a fala gravada ao celular (por Bluetooth, Wearable Data Layer). */
object Celular {
    suspend fun enviarAudio(contexto: Context, arquivo: File) = withContext(Dispatchers.IO) {
        val no = acharCelular(contexto)
            ?: throw ErroPonte("Não achei o celular. Ele está perto e com o Bluetooth ligado?")
        val cc = Wearable.getChannelClient(contexto)
        try {
            val canal = Tasks.await(cc.openChannel(no, Caminhos.AUDIO), 10, TimeUnit.SECONDS)
            Tasks.await(cc.getOutputStream(canal), 10, TimeUnit.SECONDS).use { saida ->
                saida.write(arquivo.readBytes())
                saida.flush()
            }
        } catch (e: Exception) {
            Log.w(TAG, "falha ao mandar o áudio", e)
            throw ErroPonte("Não consegui mandar a fala para o celular. Tente de novo.")
        }
    }

    fun acharCelular(contexto: Context): String? = try {
        val info = Tasks.await(
            Wearable.getCapabilityClient(contexto)
                .getCapability(Caminhos.CAPACIDADE_CELULAR, CapabilityClient.FILTER_REACHABLE),
            5, TimeUnit.SECONDS,
        )
        val nos = info.nodes.ifEmpty {
            // o celular pode ainda não ter anunciado a capacidade: tenta quem estiver conectado
            Tasks.await(Wearable.getNodeClient(contexto).connectedNodes, 5, TimeUnit.SECONDS).toSet()
        }
        (nos.firstOrNull { it.isNearby } ?: nos.firstOrNull())?.id
    } catch (e: Exception) {
        Log.w(TAG, "não achei o celular", e)
        null
    }
}

/** Recebe do celular: "chegou", resposta, erro e avisos do PC. */
class ServicoRelogio : WearableListenerService() {
    override fun onMessageReceived(m: MessageEvent) {
        val json = try {
            JSONObject(String(m.data, Charsets.UTF_8).ifBlank { "{}" })
        } catch (e: Exception) {
            JSONObject()
        }
        fun texto(chave: String) = json.optString(chave, "").takeIf { it.isNotBlank() && it != "null" }

        when (m.path) {
            Caminhos.RECEBIDO -> Eventos.publicar(Evento.Recebido)
            Caminhos.RESPOSTA -> {
                val r = Evento.Resposta(
                    ouvido = texto("ouvido").orEmpty(),
                    resposta = texto("resposta") ?: "(o Atlas não disse nada)",
                    humor = texto("humor") ?: "neutro",
                )
                Pulso.vibrar(this, Pulso.RESPOSTA)
                if (Eventos.telaAberta) Eventos.publicar(r)
                else Pulso.notificar(this, r.resposta, MainActivity.EXTRA_RESPOSTA, r.humor)
            }
            Caminhos.ERRO -> {
                val t = texto("texto") ?: "Deu um problema."
                Pulso.vibrar(this, Pulso.ERRO)
                Eventos.publicar(Evento.Erro(t))
            }
            Caminhos.RESULTADO_PROTOCOLO -> {
                val ok = json.optBoolean("ok", false)
                val r = Evento.Protocolo(
                    nome = texto("nome").orEmpty(),
                    ok = ok,
                    mensagem = texto("mensagem") ?: if (ok) "Feito!" else "Não deu certo.",
                    humor = texto("humor") ?: if (ok) "feliz" else "triste",
                )
                Pulso.vibrar(this, if (ok) Pulso.RESPOSTA else Pulso.ERRO)
                if (Eventos.protocolosAberta) Eventos.publicar(r)
                else Pulso.notificar(this, r.mensagem, MainActivity.EXTRA_RESPOSTA, r.humor)
            }
            Caminhos.AVISO -> {
                val t = texto("texto") ?: return
                Pulso.vibrar(this, Pulso.AVISO)
                Pulso.notificar(this, t, MainActivity.EXTRA_AVISO, "surpreso")
                Eventos.publicar(Evento.Aviso(t))
            }
        }
    }
}

/** Vibração e notificação no pulso. */
object Pulso {
    val RESPOSTA = longArrayOf(0, 120)
    val ERRO = longArrayOf(0, 60, 80, 60)
    val AVISO = longArrayOf(0, 400, 200, 400, 200, 400)
    private const val CANAL = "avisos"
    private var proximoId = 1

    fun vibrar(contexto: Context, padrao: LongArray) {
        val v: Vibrator? = if (Build.VERSION.SDK_INT >= 31) {
            contexto.getSystemService(VibratorManager::class.java)?.defaultVibrator
        } else {
            @Suppress("DEPRECATION")
            contexto.getSystemService(Vibrator::class.java)
        }
        v?.vibrate(VibrationEffect.createWaveform(padrao, -1))
    }

    fun notificar(contexto: Context, texto: String, extra: String, humor: String) {
        val nm = contexto.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CANAL, "Avisos do Atlas", NotificationManager.IMPORTANCE_HIGH)
        )
        val abrir = PendingIntent.getActivity(
            contexto, proximoId,
            Intent(contexto, MainActivity::class.java)
                .putExtra(extra, texto)
                .putExtra(MainActivity.EXTRA_HUMOR, humor)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val n = NotificationCompat.Builder(contexto, CANAL)
            .setSmallIcon(R.drawable.ic_notificacao)
            .setContentTitle("Atlas")
            .setContentText(texto)
            .setStyle(NotificationCompat.BigTextStyle().bigText(texto))
            .setColor(0xFFFFB6D5.toInt())
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(abrir)
            .build()
        try {
            NotificationManagerCompat.from(contexto).notify(proximoId++, n)
        } catch (_: SecurityException) {
            // sem permissão de notificação: a vibração já avisou
        }
    }
}
