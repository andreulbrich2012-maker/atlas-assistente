package br.atlas.assistente.celular

import org.json.JSONException
import org.json.JSONObject

/** O que o QR do PC traz (ou o que o usuário digitou): endereços do Atlas e o código de 6 dígitos. */
data class DadosPareamento(
    val lan: String?,
    val tailscale: String?,
    val codigo: String,
)

object Pareamento {
    const val PORTA_PADRAO = 8765

    /**
     * Lê o texto do QR: {"atlas": 1, "lan": "http://...:8765", "tailscale": "http://...:8765", "codigo": "123456"}.
     * Devolve null se não for um QR do Atlas.
     */
    fun lerQr(texto: String): DadosPareamento? {
        val o = try {
            JSONObject(texto.trim())
        } catch (e: JSONException) {
            return null
        }
        if (!o.has("atlas")) return null
        val codigo = Json.texto(o, "codigo")?.trim() ?: return null
        val lan = normalizarUrl(Json.texto(o, "lan"))
        val tailscale = normalizarUrl(Json.texto(o, "tailscale"))
        if (lan == null && tailscale == null) return null
        return DadosPareamento(lan, tailscale, codigo)
    }

    /** Pareamento digitado à mão. Devolve null (com o motivo) se faltar algo. */
    fun manual(codigo: String, lan: String, tailscale: String): Result<DadosPareamento> {
        val cod = codigo.filter { it.isDigit() }
        if (cod.length < 4) return Result.failure(IllegalArgumentException("Digite o código que aparece no PC."))
        val l = normalizarUrl(lan)
        val t = normalizarUrl(tailscale)
        if (l == null && t == null) return Result.failure(IllegalArgumentException("Digite o endereço do PC."))
        return Result.success(DadosPareamento(l, t, cod))
    }

    /**
     * "10.0.0.5" → "http://10.0.0.5:8765"; tira a barra do fim.
     * Só aceita http/https com um host; o resto vira null.
     */
    fun normalizarUrl(bruto: String?): String? {
        var s = bruto?.trim()?.trimEnd('/') ?: return null
        if (s.isEmpty()) return null
        if (!s.contains("://")) s = "http://$s"
        val esquema = s.substringBefore("://").lowercase()
        if (esquema != "http" && esquema != "https") return null
        val resto = s.substringAfter("://")
        var autoridade = resto.substringBefore("/")
        val caminho = resto.substring(autoridade.length).trimEnd('/')
        if (autoridade.isEmpty() || autoridade.any { it.isWhitespace() }) return null
        if (!autoridade.contains(':')) autoridade = "$autoridade:$PORTA_PADRAO"
        val porta = autoridade.substringAfterLast(':').toIntOrNull() ?: return null
        if (porta !in 1..65535) return null
        val host = autoridade.substringBeforeLast(':')
        if (host.isEmpty()) return null
        return "$esquema://$autoridade$caminho"
    }
}
