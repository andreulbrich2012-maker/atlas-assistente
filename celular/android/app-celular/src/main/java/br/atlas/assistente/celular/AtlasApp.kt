package br.atlas.assistente.celular

import android.app.Application
import android.content.Context
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow

class AtlasApp : Application() {
    lateinit var guardado: Guardado
        private set
    lateinit var api: AtlasApi
        private set

    override fun onCreate() {
        super.onCreate()
        guardado = GuardadoPrefs(this)
        api = AtlasApi(guardado)
        Notificacoes.criarCanais(this)
    }
}

val Context.atlas: AtlasApp get() = applicationContext as AtlasApp

/** Coisas que chegam por fora da tela (serviço de avisos, ponte do relógio) e a tela mostra. */
object Novidades {
    private val _avisos = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val avisos: SharedFlow<String> = _avisos
    private val _doRelogio = MutableSharedFlow<RespostaAtlas>(extraBufferCapacity = 4)
    val doRelogio: SharedFlow<RespostaAtlas> = _doRelogio

    fun aviso(texto: String) {
        _avisos.tryEmit(texto)
    }

    fun conversaDoRelogio(r: RespostaAtlas) {
        _doRelogio.tryEmit(r)
    }
}

/** Caminhos do Data Layer (iguais no app do relógio). */
object Caminhos {
    const val AUDIO = "/atlas/audio"         // relógio → celular (canal com o m4a)
    const val RECEBIDO = "/atlas/recebido"   // celular → relógio: chegou, estou pensando
    const val RESPOSTA = "/atlas/resposta"   // celular → relógio: {"ouvido","resposta","humor"}
    const val ERRO = "/atlas/erro"           // celular → relógio: {"texto"}
    const val AVISO = "/atlas/aviso"         // celular → relógio: {"texto"} (alarme, lembrete)
    const val PROTOCOLO = "/atlas/protocolo" // relógio → celular: {"nome"} (cheguei, sair, dormir...)
    const val RESULTADO_PROTOCOLO = "/atlas/protocolo/resultado" // celular → relógio: {"nome","ok","mensagem","humor"}
    const val CAPACIDADE_RELOGIO = "atlas_relogio"
}
