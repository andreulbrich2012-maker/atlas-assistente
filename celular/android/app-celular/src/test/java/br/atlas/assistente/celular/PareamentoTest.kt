package br.atlas.assistente.celular

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PareamentoTest {
    @Test
    fun leQrDoAtlas() {
        val d = Pareamento.lerQr(
            """{"atlas": 1, "lan": "http://10.0.0.5:8765", "tailscale": "http://100.64.0.7:8765/", "codigo": "123456"}"""
        )!!
        assertEquals("http://10.0.0.5:8765", d.lan)
        assertEquals("http://100.64.0.7:8765", d.tailscale)
        assertEquals("123456", d.codigo)
    }

    @Test
    fun codigoNumericoESemTailscale() {
        val d = Pareamento.lerQr("""{"atlas": 1, "lan": "10.0.0.5", "tailscale": null, "codigo": 42}""")!!
        assertEquals("http://10.0.0.5:8765", d.lan)
        assertNull(d.tailscale)
        assertEquals("42", d.codigo)
    }

    @Test
    fun recusaQrQueNaoEDoAtlas() {
        assertNull(Pareamento.lerQr("https://exemplo.com"))
        assertNull(Pareamento.lerQr("""{"lan": "http://1.2.3.4:8765", "codigo": "1"}"""))
        assertNull(Pareamento.lerQr("""{"atlas": 1, "codigo": "123456"}"""))
        assertNull(Pareamento.lerQr("""{"atlas": 1, "lan": "http://1.2.3.4:8765"}"""))
    }

    @Test
    fun normalizaEnderecos() {
        assertEquals("http://10.0.0.5:8765", Pareamento.normalizarUrl(" 10.0.0.5:8765/ "))
        assertEquals("http://pc.local:9000", Pareamento.normalizarUrl("http://pc.local:9000"))
        assertNull(Pareamento.normalizarUrl(""))
        assertNull(Pareamento.normalizarUrl("ftp://pc:21"))
        assertNull(Pareamento.normalizarUrl("http://pc:porta"))
    }

    @Test
    fun pareamentoManual() {
        val ok = Pareamento.manual("12 34 56", "10.0.0.5", "")
        assertEquals("123456", ok.getOrThrow().codigo)
        assertTrue(Pareamento.manual("", "10.0.0.5", "").isFailure)
        assertTrue(Pareamento.manual("123456", "", " ").isFailure)
    }
}
