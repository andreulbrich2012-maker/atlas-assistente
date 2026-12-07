package br.atlas.assistente.celular

import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import java.io.File
import java.time.ZoneOffset

class AtlasApiTest {
    private class Memoria : Guardado {
        override var lan: String? = null
        override var tailscale: String? = null
        override var token: String? = null
        override var avisosLigados = false
    }

    private lateinit var pc: MockWebServer
    private lateinit var g: Memoria
    private lateinit var api: AtlasApi
    private val pedidos = mutableListOf<RecordedRequest>()

    private val respostaFala =
        """{"ouvido": "que horas são", "resposta": "São três da tarde.", "humor": "feliz", "audio": "/api/audio/abc.mp3"}"""

    @Before
    fun abrir() {
        pc = MockWebServer()
        pc.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                pedidos += request
                val auth = request.getHeader("Authorization")
                val caminho = request.path.orEmpty()
                if (caminho == "/api/ping") return MockResponse().setBody("""{"atlas": true, "versao": 1}""")
                if (caminho == "/api/parear") {
                    val corpo = JSONObject(request.body.readUtf8())
                    return if (corpo.getString("codigo") == "123456" && corpo.getString("aparelho") == "celular")
                        MockResponse().setBody("""{"token": "segredo"}""")
                    else MockResponse().setResponseCode(403).setBody("""{"detail": "código errado"}""")
                }
                if (auth != "Bearer segredo") return MockResponse().setResponseCode(401)
                return when {
                    caminho == "/api/falar" -> MockResponse().setBody(respostaFala)
                    caminho == "/api/protocolos" -> MockResponse().setBody(
                        """{"protocolos": [{"nome": "dormir", "titulo": "Dormir", "emoji": "🌙", "cor": "#AAB4FF", "descricao": "Boa noite"}]}"""
                    )
                    caminho == "/api/protocolo" -> {
                        val nome = JSONObject(request.body.readUtf8()).getString("nome")
                        MockResponse().setBody("""{"ok": true, "mensagem": "Boa noite! Apagando tudo.", "humor": "dormindo", "nome": "$nome"}""")
                    }
                    caminho == "/api/texto" && request.body.readUtf8().contains("ocupado") ->
                        MockResponse().setResponseCode(409)
                            .setBody("""{"detail": "O Atlas está conversando no PC agora."}""")
                    caminho == "/api/texto" -> MockResponse().setBody(respostaFala)
                    caminho == "/api/estado" -> MockResponse().setBody(
                        """{"estado": "parado", "humor": null, "tocando": "Música de teste — Banda", "proximo_evento": null}"""
                    )
                    caminho.startsWith("/api/audio/") -> MockResponse().setBody("ID3mp3")
                    caminho == "/api/sessoes" -> MockResponse().setBody(
                        """{"sessoes": [{"titulo": "Atlas", "atividade_em": 1765000000.5, "remote": true},
                            {"titulo": "Projeto Mapa", "atividade_em": null, "remote": false}]}"""
                    )
                    caminho == "/api/sessoes/remote" && request.body.readUtf8().contains("todas") ->
                        MockResponse().setResponseCode(503)
                            .setBody("""{"detail": "As sessões do Claude ainda não estão disponíveis no PC."}""")
                    caminho == "/api/sessoes/remote" ->
                        MockResponse().setBody("""{"ok": true, "mensagem": "Ligado."}""")
                    else -> MockResponse().setResponseCode(404)
                }
            }
        }
        pc.start()
        g = Memoria()
        api = AtlasApi(g, esperaCasaMs = 500, esperaTailscaleMs = 500)
    }

    @After
    fun fechar() = pc.shutdown()

    private fun url() = pc.url("/").toString().trimEnd('/')

    @Test
    fun parearGuardaTokenEEnderecos() {
        val token = api.parear(DadosPareamento(url(), null, "123456"), "Galaxy A22")
        assertEquals("segredo", token)
        assertEquals("segredo", g.token)
        assertEquals(url(), g.lan)
        assertTrue(api.pareado)
    }

    @Test
    fun codigoErradoDaMensagemClara() {
        try {
            api.parear(DadosPareamento(url(), null, "000000"), "x")
            fail()
        } catch (e: AtlasErro) {
            assertTrue(e.message!!.contains("código"))
        }
        assertNull(g.token)
    }

    @Test
    fun usaTailscaleQuandoACasaNaoResponde() {
        g.lan = "http://127.0.0.1:1" // porta fechada
        g.tailscale = url()
        g.token = "segredo"
        assertEquals(url(), api.base())
        assertEquals(Rota.TAILSCALE, api.rota)
    }

    @Test
    fun falarMandaMultipartComToken() {
        g.lan = url(); g.token = "segredo"
        val audio = File.createTempFile("fala", ".m4a").apply { writeBytes(ByteArray(2000) { 1 }) }
        val r = api.falar(audio)
        assertEquals("que horas são", r.ouvido)
        assertEquals("São três da tarde.", r.resposta)
        assertEquals("feliz", r.humor)
        assertEquals("/api/audio/abc.mp3", r.audio)
        val pedido = pedidos.last { it.path == "/api/falar" }
        assertEquals("Bearer segredo", pedido.getHeader("Authorization"))
        assertTrue(pedido.getHeader("Content-Type")!!.startsWith("multipart/form-data"))
        assertTrue(pedido.body.readUtf8().contains("name=\"audio\""))
        audio.delete()
    }

    @Test
    fun textoEstadoEAudio() {
        g.lan = url(); g.token = "segredo"
        assertEquals("São três da tarde.", api.texto("que horas são").resposta)
        val e = api.estado()
        assertEquals("parado", e.estado)
        assertNull(e.humor)
        assertEquals("Música de teste — Banda", e.tocando)
        assertNull(e.proximoEvento)
        val mp3 = File.createTempFile("resp", ".mp3")
        api.baixarAudio("/api/audio/abc.mp3", mp3)
        assertEquals("ID3mp3", mp3.readText())
        mp3.delete()
    }

    @Test
    fun pcOcupadoMostraORecado() {
        g.lan = url(); g.token = "segredo"
        try {
            api.texto("ocupado")
            fail()
        } catch (e: AtlasErro) {
            assertEquals("O Atlas está conversando no PC agora.", e.message)
        }
    }

    @Test
    fun tokenRecusadoPedeParearDeNovo() {
        g.lan = url(); g.token = "velho"
        try {
            api.estado()
            fail()
        } catch (e: AtlasErro) {
            assertEquals(AtlasApi.SEM_PERMISSAO, e.message)
        }
    }

    @Test
    fun semPcDaErroAmigavel() {
        g.lan = "http://127.0.0.1:1"; g.token = "segredo"
        try {
            api.estado()
            fail()
        } catch (e: AtlasErro) {
            assertTrue(e.message!!.startsWith("Não achei o Atlas"))
        }
        assertFalse(api.ping("http://127.0.0.1:1", 300))
    }

    @Test
    fun eventosDoWebSocket() {
        assertEquals(EventoAtlas.Aviso("Hora da escola!"), AtlasApi.lerEvento("""{"tipo": "aviso", "texto": "Hora da escola!"}"""))
        val e = AtlasApi.lerEvento("""{"tipo": "estado", "estado": "falando", "humor": "feliz", "tocando": null}""")
        assertEquals("falando", (e as EventoAtlas.Estado).estado.estado)
        assertEquals(EventoAtlas.Outro, AtlasApi.lerEvento("lixo"))
    }

    @Test
    fun proximoEventoFormatado() {
        val agora = 1_765_000_000_000L // ms
        val utc = ZoneOffset.UTC
        val timer = JSONObject("""{"tipo": "timer", "quando": ${agora / 1000 + 300}, "texto": "macarrão"}""")
        assertEquals("Timer: macarrão — em 5 min", AtlasApi.formatarEvento(timer, agora, utc))
        val amanha = JSONObject("""{"tipo": "alarme", "quando": ${agora / 1000 + 86_400}, "nome": "acordar"}""")
        assertTrue(AtlasApi.formatarEvento(amanha, agora, utc)!!.startsWith("Alarme: acordar — amanhã "))
        val estado = AtlasApi.lerEstado(
            """{"estado": "parado", "proximo_evento": {"tipo": "lembrete", "quando": ${agora / 1000 + 600}, "texto": "beber água"}}""",
            agora,
        )
        assertEquals("Lembrete: beber água — em 10 min", estado.proximoEvento)
    }

    @Test
    fun sessoesEMandarLigarRemote() {
        g.lan = url()
        g.token = "segredo"
        val lista = api.sessoes()
        assertEquals(listOf("Atlas", "Projeto Mapa"), lista.map { it.titulo })
        assertEquals(1_765_000_000_500L, lista[0].atividadeMs)
        assertTrue(lista[0].remote)
        assertNull(lista[1].atividadeMs)
        assertEquals(ResultadoRemote(true, "Ligado."), api.ligarRemote("Projeto Mapa"))
        val pedido = pedidos.last { it.path == "/api/sessoes/remote" }
        assertEquals("Bearer segredo", pedido.getHeader("Authorization"))
        try {
            api.ligarRemote("todas")
            fail("devia dar erro")
        } catch (e: AtlasErro) {
            assertEquals("As sessões do Claude ainda não estão disponíveis no PC.", e.message)
        }
    }

    @Test
    fun haQuantoTempoAmigavel() {
        val agora = 1_765_000_000_000L
        assertEquals("agora mesmo", AtlasApi.haQuantoTempo(agora - 20_000, agora))
        assertEquals("há 5 min", AtlasApi.haQuantoTempo(agora - 5 * 60_000, agora))
        assertEquals("há 3 h", AtlasApi.haQuantoTempo(agora - 3 * 3_600_000, agora))
        assertEquals("ontem", AtlasApi.haQuantoTempo(agora - 30 * 3_600_000L, agora))
        assertEquals("há 4 dias", AtlasApi.haQuantoTempo(agora - 4 * 86_400_000L, agora))
        assertEquals("sem atividade", AtlasApi.haQuantoTempo(null, agora))
    }

    @Test
    fun protocolosListaERoda() {
        g.lan = url(); g.token = "segredo"
        val lista = api.protocolos()
        assertEquals(listOf("dormir"), lista.map { it.nome })
        assertEquals("🌙", lista[0].emoji)
        val r = api.protocolo("dormir")
        assertTrue(r.ok)
        assertEquals("dormindo", r.humor)
        assertEquals("Boa noite! Apagando tudo.", r.mensagem)
        assertEquals("POST", pedidos.last { it.path == "/api/protocolo" }.method)
    }
}
