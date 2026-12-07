package br.atlas.assistente.celular

import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationManagerCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.util.concurrent.TimeUnit

/**
 * Serviço opcional (desligado por padrão, para não gastar bateria): mantém o WebSocket
 * /api/eventos aberto, mostra os avisos do PC (alarmes, lembretes) como notificação e
 * repassa cada aviso para o relógio vibrar.
 */
class ServicoEventos : Service() {
    private val escopo = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var laco: Job? = null
    @Volatile private var socket: WebSocket? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        val tipo = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
        ServiceCompat.startForeground(
            this, Notificacoes.ID_SERVICO,
            Notificacoes.servico(this, "Procurando o PC..."), tipo,
        )
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val g = atlas.guardado
        if (!g.avisosLigados || g.token.isNullOrBlank()) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (laco?.isActive != true) laco = escopo.launch { manterConectado() }
        return START_STICKY
    }

    private suspend fun manterConectado() {
        val api = atlas.api
        val cliente = api.http.newBuilder()
            .readTimeout(0, TimeUnit.MILLISECONDS)
            .pingInterval(30, TimeUnit.SECONDS)
            .build()
        var espera = 2_000L
        while (escopo.isActive) {
            val url = try {
                api.urlEventos()
            } catch (e: AtlasErro) {
                null
            }
            if (url == null) {
                mostrar("PC fora do alcance. Tentando de novo...")
            } else {
                val fechou = CompletableDeferred<Unit>()
                socket = cliente.newWebSocket(Request.Builder().url(url).build(), object : WebSocketListener() {
                    override fun onOpen(webSocket: WebSocket, response: Response) {
                        espera = 2_000L
                        mostrar(if (api.rota == Rota.CASA) "Ligado ao Atlas (em casa)" else "Ligado ao Atlas (Tailscale)")
                    }

                    override fun onMessage(webSocket: WebSocket, text: String) {
                        when (val ev = AtlasApi.lerEvento(text)) {
                            is EventoAtlas.Aviso -> escopo.launch { avisar(ev.texto) }
                            else -> Unit
                        }
                    }

                    override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                        fechou.complete(Unit)
                    }

                    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                        fechou.complete(Unit)
                    }
                })
                fechou.await()
                socket = null
                mostrar("Conexão com o PC caiu. Tentando de novo...")
            }
            delay(espera)
            espera = (espera * 2).coerceAtMost(60_000L)
        }
    }

    private fun avisar(texto: String) {
        Notificacoes.aviso(this, texto)
        Novidades.aviso(texto)
        Relogio.mandarAviso(this, texto)
    }

    private fun mostrar(texto: String) {
        try {
            NotificationManagerCompat.from(this)
                .notify(Notificacoes.ID_SERVICO, Notificacoes.servico(this, texto))
        } catch (_: SecurityException) {
        }
    }

    override fun onDestroy() {
        socket?.close(1000, "tchau")
        escopo.cancel()
        super.onDestroy()
    }

    companion object {
        fun ligar(contexto: Context) {
            ContextCompat.startForegroundService(contexto, Intent(contexto, ServicoEventos::class.java))
        }

        fun desligar(contexto: Context) {
            contexto.stopService(Intent(contexto, ServicoEventos::class.java))
        }
    }
}
