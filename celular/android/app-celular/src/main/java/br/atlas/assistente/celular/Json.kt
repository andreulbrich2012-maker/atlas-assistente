package br.atlas.assistente.celular

import org.json.JSONArray
import org.json.JSONObject

/** Leitura tolerante dos JSONs do PC (o servidor pode mandar texto, número, objeto ou null). */
object Json {
    private val PRINCIPAIS = listOf("titulo", "título", "nome", "texto", "musica", "música", "descricao", "resumo")
    private val SECUNDARIOS = listOf("artista", "quando", "hora", "horario", "horário", "inicio", "início")

    fun texto(o: JSONObject, chave: String): String? = paraTexto(o.opt(chave))

    fun paraTexto(v: Any?): String? = when (v) {
        null, JSONObject.NULL -> null
        is String -> v.trim().ifEmpty { null }
        is Boolean -> if (v) "sim" else null
        is Number -> v.toString()
        is JSONObject -> {
            val principal = PRINCIPAIS.firstNotNullOfOrNull { paraTexto(v.opt(it)) }
            val secundario = SECUNDARIOS.firstNotNullOfOrNull { paraTexto(v.opt(it)) }
            when {
                principal != null && secundario != null -> "$principal — $secundario"
                principal != null -> principal
                secundario != null -> secundario
                v.length() == 0 -> null
                else -> v.toString()
            }
        }
        is JSONArray -> (0 until v.length()).mapNotNull { paraTexto(v.opt(it)) }
            .joinToString(", ").ifEmpty { null }
        else -> v.toString()
    }
}
