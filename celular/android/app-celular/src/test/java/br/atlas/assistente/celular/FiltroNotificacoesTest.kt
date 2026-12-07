package br.atlas.assistente.celular

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FiltroNotificacoesTest {
    private fun ignora(
        pacote: String = "com.whatsapp",
        emAndamento: Boolean = false,
        resumo: Boolean = false,
        categoria: String? = "msg",
        importancia: Int = 3,          // IMPORTANCE_DEFAULT
        sistema: Boolean = false,
        titulo: String = "Maria",
        texto: String = "oi, tudo bem?",
    ) = FiltroNotificacoes.ignorar(pacote, "br.atlas.assistente", emAndamento, resumo, categoria,
        importancia, sistema, titulo, texto)

    @Test
    fun mensagemNormalPassa() = assertFalse(ignora())

    @Test
    fun ignoraEmAndamentoSilenciosaSistemaEOProprioAtlas() {
        assertTrue(ignora(emAndamento = true))
        assertTrue(ignora(resumo = true))
        assertTrue(ignora(importancia = 2))                         // IMPORTANCE_LOW = silenciosa
        assertTrue(ignora(categoria = "progress"))
        assertTrue(ignora(categoria = "transport"))
        assertTrue(ignora(pacote = "br.atlas.assistente"))
        assertTrue(ignora(pacote = "com.android.systemui"))
        assertTrue(ignora(pacote = "com.samsung.android.lool", sistema = true))
        assertTrue(ignora(titulo = "", texto = " "))
        // SMS do Samsung é app de sistema, mas é mensagem: passa
        assertFalse(ignora(pacote = "com.samsung.android.messaging", sistema = true))
        // importância desconhecida não bloqueia
        assertFalse(ignora(importancia = -1000))
    }

    @Test
    fun bancoVaiSemConteudo() {
        val n = FiltroNotificacoes.montar("Nubank", "com.nu.production", "Compra aprovada", "R$ 32,90 na padaria", 1_000L)
        assertTrue(n.sensivel)
        assertEquals("", n.titulo)
        assertEquals("", n.texto)
        assertEquals("Nubank", n.app)
        assertTrue(FiltroNotificacoes.montar("Itaú", "com.itau", "a", "b", 0).sensivel)
        assertTrue(FiltroNotificacoes.montar("KeePass", "com.kunzisoft.keepass.free", "a", "b", 0).sensivel)
    }

    @Test
    fun codigosESenhasVaoSemConteudo() {
        for (texto in listOf(
            "Seu código de verificação é 482913", "Use 123-456 para entrar", "Sua senha temporária",
            "OTP: 9981", "Código Uber: 4821", "your login code is 55555",
        )) {
            val n = FiltroNotificacoes.montar("Mensagens", "com.samsung.android.messaging", "MeuBanco", texto, 0)
            assertTrue(texto, n.sensivel)
            assertEquals("", n.texto)
        }
    }

    @Test
    fun conversaNormalNaoEhSensivel() {
        val n = FiltroNotificacoes.montar("WhatsApp", "com.whatsapp", "Mãe", "Vem jantar às 8?", 5_000L)
        assertFalse(n.sensivel)
        assertEquals("Mãe", n.titulo)
        assertEquals("Vem jantar às 8?", n.texto)
    }

    @Test
    fun textoLongoFicaCurto() {
        val n = FiltroNotificacoes.montar("WhatsApp", "com.whatsapp", "Grupo", "bla ".repeat(200), 0)
        assertTrue(n.texto.length <= FiltroNotificacoes.TEXTO_MAXIMO)
        assertTrue(n.texto.endsWith("…"))
    }

    @Test
    fun duetEhReconhecido() {
        assertTrue(FiltroNotificacoes.ehDuet("com.anthropic.claude", "Claude", null, "Oi"))
        assertTrue(FiltroNotificacoes.ehDuet("com.qualquer", "App", "Claude Duet", "Oi"))
        assertTrue(FiltroNotificacoes.ehDuet("com.qualquer", "Duet", null, "Oi"))
        assertFalse(FiltroNotificacoes.ehDuet("com.whatsapp", "WhatsApp", "Mensagens", "Mãe"))
    }

    @Test
    fun duetVaiInteiroEMarcado() {
        val longo = "Lembrei que amanhã às 1830 tem a consulta; " + "detalhe ".repeat(60)
        val n = FiltroNotificacoes.montarDuet("Claude", "com.anthropic.claude", "Duet", longo, 2_000L)
        assertTrue(n.duet)
        assertFalse(n.sensivel)                       // "1830" não é código para o Duet
        assertTrue(n.texto.length > FiltroNotificacoes.TEXTO_MAXIMO)
        val o = n.json()
        assertEquals("duet", o.getString("origem"))
        assertTrue(o.getBoolean("prioridade"))
        val codigo = FiltroNotificacoes.montarDuet("Claude", "com.anthropic.claude", "Duet", "Seu código: 482913", 0)
        assertTrue(codigo.sensivel)
        assertEquals("", codigo.texto)
        // notificação comum não leva "origem"
        assertFalse(FiltroNotificacoes.montar("WhatsApp", "com.whatsapp", "Mãe", "oi", 0).json().has("origem"))
    }

    @Test
    fun corpoDoPost() {
        val n = FiltroNotificacoes.montar("WhatsApp", "com.whatsapp", "Mãe", "oi", 1_700_000_000_000L)
        val o = JSONObject(FiltroNotificacoes.corpo(listOf(n))).getJSONArray("notificacoes").getJSONObject(0)
        assertEquals("WhatsApp", o.getString("app"))
        assertEquals("Mãe", o.getString("titulo"))
        assertEquals(1_700_000_000.0, o.getDouble("quando"), 0.001)
        assertFalse(o.getBoolean("sensivel"))
    }
}
