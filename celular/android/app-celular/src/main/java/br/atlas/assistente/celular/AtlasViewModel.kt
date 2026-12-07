package br.atlas.assistente.celular

import android.app.Application
import android.os.Build
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

enum class Fase { PARADO, OUVINDO, PENSANDO, FALANDO }

data class TelaEstado(
    val pareado: Boolean,
    val pareando: Boolean = false,
    val fase: Fase = Fase.PARADO,
    val humor: String = "neutro",
    val ouvido: String = "",
    val resposta: String = "",
    val erro: String? = null,
    val estado: EstadoAtlas? = null,
    val conexao: String = "Procurando o PC...",
    val conectado: Boolean = false,
    val avisosLigados: Boolean = false,
    val aviso: String? = null,
    val lan: String? = null,
    val tailscale: String? = null,
    val sessoes: SessoesEstado = SessoesEstado(),
    val protocolos: ProtocolosEstado = ProtocolosEstado(),
)

/** A aba "Protocolos": os 5 atalhos de um toque (os mesmos do relógio). */
data class ProtocolosEstado(
    val rodando: String? = null,               // nome do protocolo esperando o PC
    val resultado: ResultadoProtocolo? = null,
)

/** A aba "Sessões": as sessões do Claude no PC e o Remote Control de cada uma. */
data class SessoesEstado(
    val lista: List<SessaoClaude> = emptyList(),
    val carregando: Boolean = false,
    val carregouUmaVez: Boolean = false,
    val erro: String? = null,
    val recado: String? = null,
    val ligando: Set<String> = emptySet(),     // títulos (ou "todas") esperando o PC
)

class AtlasViewModel(app: Application) : AndroidViewModel(app) {
    private val atlasApp = app as AtlasApp
    private val api = atlasApp.api
    private val guardado = atlasApp.guardado
    private val gravador = Gravador(app)
    private val tocador = Tocador()

    private val _tela = MutableStateFlow(
        TelaEstado(
            pareado = api.pareado,
            avisosLigados = guardado.avisosLigados,
            lan = guardado.lan,
            tailscale = guardado.tailscale,
        )
    )
    val tela: StateFlow<TelaEstado> = _tela

    init {
        viewModelScope.launch {
            Novidades.avisos.collect { t -> _tela.update { it.copy(aviso = t) } }
        }
        viewModelScope.launch {
            Novidades.doRelogio.collect { r ->
                _tela.update { it.copy(ouvido = "⌚ " + r.ouvido, resposta = r.resposta, humor = r.humor, erro = null) }
            }
        }
    }

    // ------------------------------------------------------------ pareamento
    fun parearComQr(texto: String) {
        val dados = Pareamento.lerQr(texto)
        if (dados == null) {
            _tela.update { it.copy(erro = "Esse QR não é do Atlas. Abra o pareamento no PC.") }
            return
        }
        parear(dados)
    }

    fun parearManual(codigo: String, lan: String, tailscale: String) {
        Pareamento.manual(codigo, lan, tailscale)
            .onSuccess { parear(it) }
            .onFailure { e -> _tela.update { it.copy(erro = e.message) } }
    }

    private fun parear(dados: DadosPareamento) {
        _tela.update { it.copy(pareando = true, erro = null) }
        viewModelScope.launch {
            val nome = listOf(Build.MANUFACTURER.replaceFirstChar { it.uppercase() }, Build.MODEL)
                .joinToString(" ")
            try {
                withContext(Dispatchers.IO) { api.parear(dados, nome) }
                _tela.update {
                    it.copy(
                        pareado = true, pareando = false, humor = "feliz",
                        resposta = "Pronto! Agora é só segurar o botão e falar.",
                        lan = guardado.lan, tailscale = guardado.tailscale,
                    )
                }
                atualizarEstado()
            } catch (e: AtlasErro) {
                _tela.update { it.copy(pareando = false, erro = e.message) }
            }
        }
    }

    fun esquecerPareamento() {
        ServicoEventos.desligar(getApplication())
        api.esquecer()
        _tela.value = TelaEstado(pareado = false)
    }

    // ------------------------------------------------------------ conversa
    fun comecarAOuvir(): Boolean {
        tocador.parar()
        if (!gravador.comecar()) {
            _tela.update { it.copy(erro = "Não consegui usar o microfone.") }
            return false
        }
        _tela.update { it.copy(fase = Fase.OUVINDO, humor = "ouvindo", erro = null) }
        return true
    }

    fun pararDeOuvir() {
        if (!gravador.gravando) return
        val arquivo = gravador.parar()
        if (arquivo == null) {
            _tela.update {
                it.copy(fase = Fase.PARADO, humor = "neutro", erro = "Segure o botão enquanto fala.")
            }
            return
        }
        perguntar { api.falar(arquivo) }
    }

    fun mandarTexto(texto: String) {
        val t = texto.trim()
        if (t.isEmpty()) return
        tocador.parar()
        perguntar { api.texto(t) }
    }

    private fun perguntar(chamada: () -> RespostaAtlas) {
        _tela.update { it.copy(fase = Fase.PENSANDO, humor = "pensando", erro = null) }
        viewModelScope.launch {
            try {
                val r = withContext(Dispatchers.IO) { chamada() }
                _tela.update {
                    it.copy(ouvido = r.ouvido, resposta = r.resposta, humor = r.humor, fase = Fase.PARADO)
                }
                marcarConexao(true)
                val caminho = r.audio
                if (caminho != null) {
                    val mp3 = withContext(Dispatchers.IO) {
                        try {
                            api.baixarAudio(caminho, File(getApplication<Application>().cacheDir, "resposta.mp3"))
                        } catch (e: AtlasErro) {
                            null
                        }
                    }
                    if (mp3 != null) {
                        _tela.update { it.copy(fase = Fase.FALANDO) }
                        tocador.tocar(mp3) {
                            _tela.update { if (it.fase == Fase.FALANDO) it.copy(fase = Fase.PARADO) else it }
                        }
                    }
                }
            } catch (e: AtlasErro) {
                _tela.update { it.copy(fase = Fase.PARADO, humor = "triste", erro = e.message) }
                if (e.message == AtlasApi.SEM_PERMISSAO || e.message?.startsWith("Não achei") == true) {
                    marcarConexao(false)
                }
            }
        }
    }

    fun calar() {
        tocador.parar()
        _tela.update { if (it.fase == Fase.FALANDO) it.copy(fase = Fase.PARADO) else it }
    }

    // ------------------------------------------------------------ estado do PC
    suspend fun atualizarEstado() {
        if (!api.pareado) return
        try {
            val e = withContext(Dispatchers.IO) { api.estado() }
            _tela.update { it.copy(estado = e) }
            marcarConexao(true)
        } catch (e: AtlasErro) {
            _tela.update { it.copy(estado = null) }
            marcarConexao(false)
        }
    }

    private fun marcarConexao(ok: Boolean) {
        val texto = when {
            !ok -> "PC fora do alcance"
            api.rota == Rota.CASA -> "Conectado em casa"
            else -> "Conectado pelo Tailscale"
        }
        _tela.update { it.copy(conexao = texto, conectado = ok) }
    }

    // ------------------------------------------------------------ sessões do Claude
    private fun sessoes(mudar: (SessoesEstado) -> SessoesEstado) =
        _tela.update { it.copy(sessoes = mudar(it.sessoes)) }

    fun carregarSessoes() {
        if (!api.pareado || _tela.value.sessoes.carregando) return
        sessoes { it.copy(carregando = true, erro = null) }
        viewModelScope.launch {
            try {
                val lista = withContext(Dispatchers.IO) { api.sessoes() }
                sessoes { it.copy(lista = lista, carregando = false, carregouUmaVez = true) }
                marcarConexao(true)
            } catch (e: AtlasErro) {
                sessoes { it.copy(carregando = false, carregouUmaVez = true, erro = e.message) }
            }
        }
    }

    /** [titulo] = uma sessão, ou "todas". */
    fun ligarRemote(titulo: String) {
        if (titulo in _tela.value.sessoes.ligando) return
        sessoes { it.copy(ligando = it.ligando + titulo, recado = null, erro = null) }
        viewModelScope.launch {
            try {
                val r = withContext(Dispatchers.IO) { api.ligarRemote(titulo) }
                sessoes {
                    it.copy(
                        ligando = it.ligando - titulo,
                        recado = r.mensagem.ifBlank { if (r.ok) "Remote Control ligado." else "Não deu certo." },
                        // marca na hora; a lista de verdade chega logo em seguida
                        lista = if (!r.ok) it.lista else it.lista.map { s ->
                            if (titulo == "todas" || s.titulo == titulo) s.copy(remote = true) else s
                        },
                    )
                }
                carregarSessoes()
            } catch (e: AtlasErro) {
                sessoes { it.copy(ligando = it.ligando - titulo, erro = e.message) }
            }
        }
    }

    fun fecharRecadoSessoes() = sessoes { it.copy(recado = null) }

    // ------------------------------------------------------------ protocolos
    fun rodarProtocolo(nome: String) {
        if (_tela.value.protocolos.rodando != null) return
        _tela.update { it.copy(protocolos = ProtocolosEstado(rodando = nome), humor = "pensando") }
        viewModelScope.launch {
            val r = try {
                withContext(Dispatchers.IO) { api.protocolo(nome) }.also { marcarConexao(true) }
            } catch (e: AtlasErro) {
                ResultadoProtocolo(nome, false, e.message ?: "Deu um problema.", "triste")
            }
            _tela.update { it.copy(protocolos = ProtocolosEstado(resultado = r), humor = r.humor) }
        }
    }

    fun fecharResultadoProtocolo() = _tela.update { it.copy(protocolos = ProtocolosEstado()) }

    // ------------------------------------------------------------ ajustes
    fun ligarAvisos(ligar: Boolean) {
        guardado.avisosLigados = ligar
        if (ligar) ServicoEventos.ligar(getApplication()) else ServicoEventos.desligar(getApplication())
        _tela.update { it.copy(avisosLigados = ligar) }
    }

    fun fecharAviso() = _tela.update { it.copy(aviso = null) }

    fun mostrarErro(texto: String) = _tela.update { it.copy(erro = texto) }

    override fun onCleared() {
        gravador.descartar()
        tocador.parar()
    }
}
