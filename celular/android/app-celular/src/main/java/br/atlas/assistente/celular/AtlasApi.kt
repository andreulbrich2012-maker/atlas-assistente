package br.atlas.assistente.celular

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.ConnectException
import java.net.NoRouteToHostException
import java.net.SocketTimeoutException
import java.net.URLEncoder
import java.net.UnknownHostException
import java.time.Instant
import java.time.ZoneId
import java.util.concurrent.TimeUnit

/** Erro com uma frase pronta para mostrar ao usuário. */
class AtlasErro(mensagem: String, causa: Throwable? = null) : Exception(mensagem, causa)

data class RespostaAtlas(
    val ouvido: String,
    val resposta: String,
    val humor: String,
    val audio: String?,
)

data class EstadoAtlas(
    val estado: String?,
    val humor: String?,
    val tocando: String?,
    val proximoEvento: String?,
)

/** Uma sessão do Claude Code no PC. [atividadeMs] = última atividade (epoch ms) ou null. */
data class SessaoClaude(
    val titulo: String,
    val atividadeMs: Long?,
    val remote: Boolean,
)

data class ResultadoRemote(val ok: Boolean, val mensagem: String)

/** Um protocolo de um toque (GET /api/protocolos). */
data class Protocolo(
    val nome: String,
    val titulo: String,
    val emoji: String,
    val cor: String,
    val descricao: String,
)

data class ResultadoProtocolo(val nome: String, val ok: Boolean, val mensagem: String, val humor: String)

sealed class EventoAtlas {
    data class Aviso(val texto: String) : EventoAtlas()
    data class Estado(val estado: EstadoAtlas) : EventoAtlas()
    data object Outro : EventoAtlas()
}

enum class Rota { CASA, TAILSCALE }

/**
 * Cliente da API do Atlas no PC (porta 8765, HTTP simples).
 * Todas as funções bloqueiam: chame fora da thread principal.
 *
 * Escolha do endereço: tenta o da rede de casa (rápido, 1,5 s); se não responder, o do Tailscale.
 * O endereço que funcionou fica guardado por 1 minuto.
 */
class AtlasApi(
    private val guardado: Guardado,
    val http: OkHttpClient = clientePadrao(),
    private val agora: () -> Long = System::currentTimeMillis,
    private val esperaCasaMs: Long = 1500,
    private val esperaTailscaleMs: Long = 4000,
) {
    @Volatile private var baseAtual: String? = null
    @Volatile private var conferidoEm = 0L

    val pareado: Boolean get() = !guardado.token.isNullOrBlank()

    val rota: Rota?
        get() = baseAtual?.let { if (it == guardado.lan) Rota.CASA else Rota.TAILSCALE }

    fun ping(base: String, esperaMs: Long): Boolean {
        val c = http.newBuilder()
            .connectTimeout(esperaMs, TimeUnit.MILLISECONDS)
            .readTimeout(esperaMs, TimeUnit.MILLISECONDS)
            .callTimeout(esperaMs + 500, TimeUnit.MILLISECONDS)
            .build()
        return try {
            c.newCall(Request.Builder().url("$base/api/ping").build()).execute().use { r ->
                r.isSuccessful && JSONObject(r.body?.string().orEmpty()).optBoolean("atlas", false)
            }
        } catch (e: Exception) {
            false
        }
    }

    /** Endereço do PC que está respondendo agora. */
    fun base(forcar: Boolean = false): String {
        val atual = baseAtual
        if (!forcar && atual != null && agora() - conferidoEm < 60_000) return atual
        val candidatos = listOfNotNull(
            guardado.lan?.let { it to esperaCasaMs },
            guardado.tailscale?.let { it to esperaTailscaleMs },
        )
        for ((url, espera) in candidatos) {
            if (ping(url, espera)) {
                baseAtual = url
                conferidoEm = agora()
                return url
            }
        }
        baseAtual = null
        throw AtlasErro(
            if (candidatos.isEmpty()) NAO_PAREADO
            else "Não achei o Atlas no PC. O PC está ligado? Fora de casa, ligue o Tailscale."
        )
    }

    /** Pareia com o código do QR. Guarda endereços e token se der certo. */
    fun parear(dados: DadosPareamento, nome: String): String {
        val corpo = JSONObject()
            .put("codigo", dados.codigo)
            .put("aparelho", "celular")
            .put("nome", nome)
            .toString()
        var falhaDeRede: Exception? = null
        for (url in listOfNotNull(dados.lan, dados.tailscale)) {
            val pedido = Request.Builder().url("$url/api/parear")
                .post(corpo.toRequestBody(TIPO_JSON)).build()
            try {
                http.newCall(pedido).execute().use { r ->
                    val txt = r.body?.string().orEmpty()
                    if (r.code in 400..499) {
                        throw AtlasErro("O código não deu certo. Gere um código novo no PC e tente de novo.")
                    }
                    if (!r.isSuccessful) throw AtlasErro("O PC respondeu com erro ${r.code}.")
                    val token = try {
                        Json.texto(JSONObject(txt), "token")
                    } catch (e: JSONException) {
                        null
                    } ?: throw AtlasErro("O PC não mandou a chave de acesso.")
                    guardado.lan = dados.lan
                    guardado.tailscale = dados.tailscale
                    guardado.token = token
                    baseAtual = url
                    conferidoEm = agora()
                    return token
                }
            } catch (e: IOException) {
                falhaDeRede = e
            }
        }
        throw AtlasErro(
            "Não consegui falar com o PC. O celular está no mesmo Wi-Fi (ou com o Tailscale ligado)?",
            falhaDeRede,
        )
    }

    fun esquecer() {
        guardado.token = null
        guardado.lan = null
        guardado.tailscale = null
        guardado.avisosLigados = false
        baseAtual = null
    }

    /** Manda a fala gravada (m4a, ogg, wav, amr ou opus). */
    fun falar(audio: File, tipo: String = "audio/mp4"): RespostaAtlas = autenticado(
        { base ->
            val corpo = MultipartBody.Builder().setType(MultipartBody.FORM)
                .addFormDataPart("audio", audio.name, audio.asRequestBody(tipo.toMediaType()))
                .build()
            Request.Builder().url("$base/api/falar").post(corpo).build()
        },
        { lerResposta(it) },
    )

    fun texto(texto: String): RespostaAtlas = autenticado(
        { base ->
            val corpo = JSONObject().put("texto", texto).toString().toRequestBody(TIPO_JSON)
            Request.Builder().url("$base/api/texto").post(corpo).build()
        },
        { lerResposta(it) },
    )

    fun estado(): EstadoAtlas = autenticado(
        { base -> Request.Builder().url("$base/api/estado").get().build() },
        { lerEstado(it) },
    )

    /** Sessões do Claude abertas no PC, a mais recente primeiro. */
    fun sessoes(): List<SessaoClaude> = autenticado(
        { base -> Request.Builder().url("$base/api/sessoes").get().build() },
        { lerSessoes(it) },
    )

    /** Liga o Remote Control de uma sessão (pelo título) ou de "todas". */
    fun ligarRemote(sessao: String): ResultadoRemote = autenticado(
        { base ->
            val corpo = JSONObject().put("sessao", sessao).toString().toRequestBody(TIPO_JSON)
            Request.Builder().url("$base/api/sessoes/remote").post(corpo).build()
        },
        { txt ->
            val o = JSONObject(txt)
            ResultadoRemote(o.optBoolean("ok", false), Json.texto(o, "mensagem").orEmpty())
        },
    )

    /** Os protocolos de um toque (cheguei, sair, dormir, festa, ultron). */
    fun protocolos(): List<Protocolo> = autenticado(
        { base -> Request.Builder().url("$base/api/protocolos").get().build() },
        { lerProtocolos(it) },
    )

    /** Roda um protocolo no PC, direto (sem o Haiku). */
    fun protocolo(nome: String): ResultadoProtocolo = autenticado(
        { base ->
            val corpo = JSONObject().put("nome", nome).toString().toRequestBody(TIPO_JSON)
            Request.Builder().url("$base/api/protocolo").post(corpo).build()
        },
        { lerResultadoProtocolo(it, nome) },
    )

    /** Notificações novas do celular → PC (só ficam na memória do PC; o Atlas lê quando pedirem). */
    fun notificacoes(lista: List<NotificacaoCelular>) = autenticado(
        { base ->
            Request.Builder().url("$base/api/notificacoes")
                .post(FiltroNotificacoes.corpo(lista).toRequestBody(TIPO_JSON)).build()
        },
        { _: String -> Unit },
    )

    /** Baixa o mp3 da resposta ("/api/audio/<id>.mp3") para [destino]. */
    fun baixarAudio(caminho: String, destino: File): File {
        autenticado({ base ->
            val url = if (caminho.startsWith("http")) caminho else base + "/" + caminho.trimStart('/')
            Request.Builder().url(url).get().build()
        }, { _: String -> Unit }, destino)
        return destino
    }

    /** URL do WebSocket de eventos (o OkHttp aceita http:// para WebSocket). */
    fun urlEventos(): String {
        val token = guardado.token ?: throw AtlasErro(NAO_PAREADO)
        return base() + "/api/eventos?token=" + URLEncoder.encode(token, "UTF-8")
    }

    private fun <T> autenticado(
        montar: (String) -> Request,
        ler: (String) -> T,
        arquivo: File? = null,
    ): T {
        val token = guardado.token?.takeIf { it.isNotBlank() } ?: throw AtlasErro(NAO_PAREADO)
        var tentativa = 0
        while (true) {
            val base = base(forcar = tentativa > 0)
            val pedido = montar(base).newBuilder().header("Authorization", "Bearer $token").build()
            try {
                http.newCall(pedido).execute().use { r ->
                    if (r.code == 401 || r.code == 403) throw AtlasErro(SEM_PERMISSAO)
                    if (r.code == 409) {
                        // o Atlas está conversando pelo microfone do PC: mostra o recado dele
                        throw AtlasErro(
                            detalhe(r.body?.string()) ?: "O Atlas está ocupado no PC agora. Tente de novo daqui a pouco."
                        )
                    }
                    if (r.code == 502 || r.code == 503) {
                        // o PC explica o que faltou (ex.: as sessões do Claude ainda não existem)
                        throw AtlasErro(
                            detalhe(r.body?.string()) ?: "O Atlas teve um problema (erro ${r.code}). Tente de novo."
                        )
                    }
                    if (!r.isSuccessful) {
                        throw AtlasErro("O Atlas teve um problema (erro ${r.code}). Tente de novo.")
                    }
                    if (arquivo != null) {
                        val corpo = r.body ?: throw AtlasErro("O áudio da resposta veio vazio.")
                        arquivo.outputStream().use { saida -> corpo.byteStream().copyTo(saida) }
                        return ler("")
                    }
                    val txt = r.body?.string().orEmpty()
                    return try {
                        ler(txt)
                    } catch (e: JSONException) {
                        throw AtlasErro("O Atlas mandou uma resposta que não entendi.", e)
                    }
                }
            } catch (e: IOException) {
                baseAtual = null
                val naoConectou = e is ConnectException || e is NoRouteToHostException ||
                    e is UnknownHostException ||
                    (e is SocketTimeoutException && e.message.orEmpty().contains("connect", true))
                if (e is SocketTimeoutException && !naoConectou) {
                    // não repete: o PC pode já ter feito o pedido (abrir algo duas vezes é pior)
                    throw AtlasErro("O Atlas demorou demais para responder.", e)
                }
                val daPraRepetir = naoConectou
                if (!daPraRepetir || tentativa >= 1) {
                    throw AtlasErro("A conexão com o PC caiu. Tente de novo.", e)
                }
                tentativa++
            }
        }
    }

    companion object {
        const val NAO_PAREADO = "Este celular ainda não foi pareado com o PC."
        const val SEM_PERMISSAO = "O PC não reconheceu este celular. Pareie de novo nos Ajustes."
        private val TIPO_JSON = "application/json; charset=utf-8".toMediaType()

        fun clientePadrao(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(5, TimeUnit.SECONDS)
            .writeTimeout(30, TimeUnit.SECONDS)
            .readTimeout(90, TimeUnit.SECONDS) // ouvir + pensar + gerar a voz leva um tempo
            .build()

        fun lerResposta(txt: String): RespostaAtlas {
            val o = JSONObject(txt)
            return RespostaAtlas(
                ouvido = Json.texto(o, "ouvido").orEmpty(),
                resposta = Json.texto(o, "resposta").orEmpty(),
                humor = Json.texto(o, "humor") ?: "neutro",
                audio = Json.texto(o, "audio"),
            )
        }

        fun lerEstado(txt: String, agoraMs: Long = System.currentTimeMillis()): EstadoAtlas =
            lerEstado(JSONObject(txt), agoraMs)

        private fun lerEstado(o: JSONObject, agoraMs: Long = System.currentTimeMillis()) = EstadoAtlas(
            estado = Json.texto(o, "estado"),
            humor = Json.texto(o, "humor"),
            tocando = Json.texto(o, "tocando"),
            proximoEvento = when (val ev = o.opt("proximo_evento")) {
                is JSONObject -> formatarEvento(ev, agoraMs)
                else -> Json.paraTexto(ev)
            },
        )

        /** "detail" do erro do servidor (FastAPI), se houver. */
        fun detalhe(corpo: String?): String? = try {
            Json.texto(JSONObject(corpo.orEmpty()), "detail")
        } catch (e: JSONException) {
            null
        }

        /**
         * {"tipo": "timer|alarme|lembrete|compromisso", "quando": <epoch s>, "texto", "nome"}
         * → "Alarme: acordar — hoje 07:00" / "Timer: macarrão — em 5 min".
         */
        fun formatarEvento(
            o: JSONObject,
            agoraMs: Long = System.currentTimeMillis(),
            zona: ZoneId = ZoneId.systemDefault(),
        ): String? {
            val tipo = when (Json.texto(o, "tipo")?.lowercase()) {
                "timer" -> "Timer"
                "alarme" -> "Alarme"
                "lembrete" -> "Lembrete"
                "compromisso" -> "Compromisso"
                null -> null
                else -> Json.texto(o, "tipo")!!.replaceFirstChar { it.uppercase() }
            }
            val oque = Json.texto(o, "texto") ?: Json.texto(o, "nome")
            val quando = (o.opt("quando") as? Number)?.toDouble()?.let { s ->
                val alvoMs = (s * 1000).toLong()
                val faltaMin = (alvoMs - agoraMs) / 60_000
                val dia = Instant.ofEpochMilli(alvoMs).atZone(zona)
                val hoje = Instant.ofEpochMilli(agoraMs).atZone(zona).toLocalDate()
                val hora = "%02d:%02d".format(dia.hour, dia.minute)
                when {
                    alvoMs <= agoraMs -> "agora"
                    faltaMin < 60 -> if (faltaMin < 1) "em menos de 1 min" else "em $faltaMin min"
                    dia.toLocalDate() == hoje -> "hoje $hora"
                    dia.toLocalDate() == hoje.plusDays(1) -> "amanhã $hora"
                    else -> "%02d/%02d $hora".format(dia.dayOfMonth, dia.monthValue)
                }
            }
            val cabeca = listOfNotNull(tipo, oque).let {
                if (it.size == 2) "${it[0]}: ${it[1]}" else it.firstOrNull()
            }
            return listOfNotNull(cabeca, quando).joinToString(" — ").ifEmpty { null }
        }

        /** {"sessoes": [{"titulo", "atividade_em" (epoch s), "remote"}]} */
        fun lerSessoes(txt: String): List<SessaoClaude> {
            val lista = JSONObject(txt).optJSONArray("sessoes") ?: return emptyList()
            return (0 until lista.length()).mapNotNull { i ->
                val o = lista.optJSONObject(i) ?: return@mapNotNull null
                val quando = (o.opt("atividade_em") as? Number)?.toDouble()
                SessaoClaude(
                    titulo = Json.texto(o, "titulo") ?: "Sem título",
                    atividadeMs = quando?.let { (it * 1000).toLong() },
                    remote = o.optBoolean("remote", false),
                )
            }
        }

        /** {"protocolos": [{"nome", "titulo", "emoji", "cor", "descricao"}]} */
        fun lerProtocolos(txt: String): List<Protocolo> {
            val lista = JSONObject(txt).optJSONArray("protocolos") ?: return emptyList()
            return (0 until lista.length()).mapNotNull { i ->
                val o = lista.optJSONObject(i) ?: return@mapNotNull null
                val nome = Json.texto(o, "nome") ?: return@mapNotNull null
                Protocolo(
                    nome = nome,
                    titulo = Json.texto(o, "titulo") ?: nome,
                    emoji = Json.texto(o, "emoji") ?: "✦",
                    cor = Json.texto(o, "cor") ?: "#FFB6D5",
                    descricao = Json.texto(o, "descricao").orEmpty(),
                )
            }
        }

        fun lerResultadoProtocolo(txt: String, nome: String = ""): ResultadoProtocolo {
            val o = JSONObject(txt)
            return ResultadoProtocolo(
                nome = Json.texto(o, "nome") ?: nome,
                ok = o.optBoolean("ok", false),
                mensagem = Json.texto(o, "mensagem").orEmpty(),
                humor = Json.texto(o, "humor") ?: "neutro",
            )
        }

        /** "agora mesmo", "há 5 min", "há 3 h", "ontem", "há 4 dias". */
        fun haQuantoTempo(ms: Long?, agoraMs: Long = System.currentTimeMillis()): String {
            if (ms == null) return "sem atividade"
            val min = (agoraMs - ms) / 60_000
            return when {
                min < 1 -> "agora mesmo"
                min < 60 -> "há $min min"
                min < 24 * 60 -> "há ${min / 60} h"
                min < 48 * 60 -> "ontem"
                else -> "há ${min / (24 * 60)} dias"
            }
        }

        fun lerEvento(txt: String): EventoAtlas {
            val o = try {
                JSONObject(txt)
            } catch (e: JSONException) {
                return EventoAtlas.Outro
            }
            return when (Json.texto(o, "tipo")) {
                "aviso" -> Json.texto(o, "texto")?.let { EventoAtlas.Aviso(it) } ?: EventoAtlas.Outro
                "estado" -> EventoAtlas.Estado(lerEstado(o))
                else -> EventoAtlas.Outro
            }
        }
    }
}
