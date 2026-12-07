package br.atlas.assistente.celular

import android.content.Context

/** O que o app lembra entre uma vez e outra. */
interface Guardado {
    var lan: String?
    var tailscale: String?
    var token: String?
    var avisosLigados: Boolean
}

class GuardadoPrefs(contexto: Context) : Guardado {
    private val p = contexto.getSharedPreferences("atlas", Context.MODE_PRIVATE)

    override var lan: String?
        get() = p.getString("lan", null)
        set(v) = p.edit().putString("lan", v).apply()
    override var tailscale: String?
        get() = p.getString("tailscale", null)
        set(v) = p.edit().putString("tailscale", v).apply()
    override var token: String?
        get() = p.getString("token", null)
        set(v) = p.edit().putString("token", v).apply()
    override var avisosLigados: Boolean
        get() = p.getBoolean("avisos", false)
        set(v) = p.edit().putBoolean("avisos", v).apply()
}
