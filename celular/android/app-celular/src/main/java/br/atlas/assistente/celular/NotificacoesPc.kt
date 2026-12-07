package br.atlas.assistente.celular

import android.app.Notification
import android.app.NotificationManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.provider.Settings
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.Executors

/**
 * Notificações do celular → PC (POST /api/notificacoes, o mesmo canal com token do resto).
 *
 * O PC só guarda as últimas ~50 na memória e o Atlas só lê quando o usuário pergunta
 * ("quem me mandou mensagem?"). Daqui saem SÓ as notificações novas de verdade: nada em
 * andamento (música, download, GPS), nada silencioso, nada de sistema, nada do próprio Atlas.
 * Banco, senha, autenticador e qualquer texto com cara de código ("código", "senha", "OTP",
 * 6 dígitos soltos...) vão sem conteúdo: só "chegou uma notificação do <app>".
 *
 * Exceção: o Claude Duet (agente proativo da Anthropic) vai com o texto completo e marcado
 * {"origem": "duet", "prioridade": true}: o PC anuncia na hora (celular/duet.py).
 *
 * Precisa da permissão "Acesso a notificações" (Ajustes do app → botão que abre a tela).
 */
data class NotificacaoCelular(
    val app: String,
    val pacote: String,
    val titulo: String,
    val texto: String,
    val quandoMs: Long,
    val sensivel: Boolean,
    val duet: Boolean = false,      // Claude Duet: o PC anuncia na hora (exceção à regra)
) {
    fun json(): JSONObject = JSONObject()
        .put("app", app)
        .put("pacote", pacote)
        .put("titulo", titulo)
        .put("texto", texto)
        .put("quando", quandoMs / 1000.0)
        .put("sensivel", sensivel)
        .apply { if (duet) put("origem", "duet").put("prioridade", true) }
}

object FiltroNotificacoes {
    const val TEXTO_MAXIMO = 200
    const val DUET_MAXIMO = 2000

    /**
     * Claude Duet (agente proativo da Anthropic). Não sabemos o pacote certo de antemão:
     * qualquer app da Anthropic (com.anthropic.*) ou com "duet" no pacote, no nome do app,
     * no canal ou no título conta como Duet.
     */
    fun ehDuet(pacote: String, app: String, canal: String?, titulo: String): Boolean =
        pacote.lowercase().startsWith("com.anthropic") ||
            listOf(pacote, app, canal.orEmpty(), titulo).any { it.contains("duet", ignoreCase = true) }

    /** No Duet só some o que parece mesmo código/senha (o texto é para ser ouvido inteiro). */
    val CODIGO_DUET = Regex(
        "c[oó]digo de (verifica|acesso|seguran|login)|senha|\\botp\\b|password|passcode|2fa|" +
            "verification code|\\b\\d{6}\\b|\\b\\d{3}[ -]\\d{3}\\b",
        RegexOption.IGNORE_CASE,
    )

    /** Bancos, carteiras, senhas e autenticadores: nunca mandam conteúdo (prefixo do pacote). */
    val PACOTES_SENSIVEIS = listOf(
        // bancos e carteiras do Brasil
        "br.com.bb.", "com.bb.", "com.itau", "br.com.itau", "com.bradesco", "br.com.bradesco",
        "com.santander", "br.com.santander", "com.nu.production", "br.com.intermedium",
        "com.c6bank", "br.com.gabba", "br.com.caixa", "com.caixa", "com.picpay",
        "com.mercadopago", "br.com.original", "com.btg", "br.com.btg", "com.neon", "br.com.neon",
        "com.inter", "br.com.sicredi", "com.sicredi", "br.com.sicoob", "com.sicoob",
        "br.com.banrisul", "com.pagbank", "br.com.uol.ps", "com.paypal", "com.xp.", "br.com.xp",
        "com.nubank", "br.com.bancopan", "com.bancopan", "br.com.safra", "br.com.daycoval",
        "com.will", "br.com.willbank", "com.recargapay", "com.ame", "br.com.ame",
        "com.samsung.android.spay", "com.google.android.apps.walletnfcrel",
        // senhas e autenticadores
        "com.x8bit.bitwarden", "com.lastpass", "com.agilebits.onepassword", "com.onepassword",
        "keepass", "com.dashlane", "com.google.android.apps.authenticator", "com.azure.authenticator",
        "com.authy", "com.okta", "com.duosecurity", "proton.android.pass", "com.samsung.android.samsungpass",
    )

    /** Textos que podem ter código/senha: vão sem conteúdo. */
    val PADRAO_SENSIVEL = Regex(
        "c[oó]digo|senha|\\bpin\\b|\\botp\\b|\\btoken\\b|verifica[çc][ãa]o|autentica|2fa|" +
            "password|passcode|\\bcode\\b|\\b\\d{3}[ -]?\\d{3}\\b|\\b\\d{4,8}\\b",
        RegexOption.IGNORE_CASE,
    )

    /** Apps de sistema que valem (mensagens e ligações); o resto do sistema fica de fora. */
    val SISTEMA_PERMITIDO = setOf(
        "com.samsung.android.messaging", "com.google.android.apps.messaging", "com.android.mms",
        "com.samsung.android.dialer", "com.google.android.dialer", "com.android.server.telecom",
        "com.samsung.android.email.provider", "com.google.android.gm", "com.whatsapp",
    )

    /** Categorias que não são "alguém me mandou algo". */
    val CATEGORIAS_IGNORADAS = setOf(
        Notification.CATEGORY_SYSTEM, Notification.CATEGORY_SERVICE, Notification.CATEGORY_TRANSPORT,
        Notification.CATEGORY_PROGRESS, Notification.CATEGORY_STATUS, Notification.CATEGORY_NAVIGATION,
        Notification.CATEGORY_ALARM, Notification.CATEGORY_STOPWATCH, Notification.CATEGORY_LOCATION_SHARING,
        "workout",
    )

    fun ehSensivel(pacote: String, titulo: String, texto: String): Boolean =
        PACOTES_SENSIVEIS.any { if ("." in it) pacote.startsWith(it) else pacote.contains(it) } ||
            PADRAO_SENSIVEL.containsMatchIn(titulo) || PADRAO_SENSIVEL.containsMatchIn(texto)

    /** true = não manda ao PC. */
    fun ignorar(
        pacote: String,
        proprioPacote: String,
        emAndamento: Boolean,
        resumoDeGrupo: Boolean,
        categoria: String?,
        importancia: Int,
        appDeSistema: Boolean,
        titulo: String,
        texto: String,
    ): Boolean = pacote == proprioPacote ||
        emAndamento ||
        resumoDeGrupo ||
        categoria in CATEGORIAS_IGNORADAS ||
        // silenciosa (sem som nem aparecer); IMPORTANCE_UNSPECIFIED = não deu para saber
        (importancia != NotificationManager.IMPORTANCE_UNSPECIFIED &&
            importancia < NotificationManager.IMPORTANCE_DEFAULT) ||
        pacote == "android" || pacote.startsWith("com.android.systemui") ||
        (appDeSistema && pacote !in SISTEMA_PERMITIDO) ||
        (titulo.isBlank() && texto.isBlank())

    fun curto(s: String, limite: Int = TEXTO_MAXIMO): String {
        val limpo = s.replace(Regex("\\s+"), " ").trim()
        return if (limpo.length <= limite) limpo else limpo.take(limite - 1).trimEnd() + "…"
    }

    /** Mensagem do Duet: texto completo, marcada para o PC anunciar. */
    fun montarDuet(app: String, pacote: String, titulo: String, texto: String, quandoMs: Long): NotificacaoCelular {
        val sensivel = CODIGO_DUET.containsMatchIn(titulo) || CODIGO_DUET.containsMatchIn(texto)
        return NotificacaoCelular(
            app = curto(app).ifBlank { pacote }, pacote = pacote,
            titulo = if (sensivel) "" else curto(titulo),
            texto = if (sensivel) "" else curto(texto, DUET_MAXIMO),
            quandoMs = quandoMs, sensivel = sensivel, duet = true,
        )
    }

    /** Monta o que vai ao PC; se for sensível, sem título nem texto. */
    fun montar(app: String, pacote: String, titulo: String, texto: String, quandoMs: Long): NotificacaoCelular {
        val sensivel = ehSensivel(pacote, titulo, texto)
        return NotificacaoCelular(
            app = curto(app).ifBlank { pacote },
            pacote = pacote,
            titulo = if (sensivel) "" else curto(titulo),
            texto = if (sensivel) "" else curto(texto),
            quandoMs = quandoMs,
            sensivel = sensivel,
        )
    }

    fun corpo(lista: List<NotificacaoCelular>): String =
        JSONObject().put("notificacoes", JSONArray().apply { lista.forEach { put(it.json()) } }).toString()
}

/** O "ouvido" das notificações. O sistema liga sozinho quando o usuário dá o acesso. */
class LeitorNotificacoes : NotificationListenerService() {
    private val envio = Executors.newSingleThreadExecutor()
    private val ultimas = LinkedHashMap<String, Int>()     // chave -> hash do conteúdo (sem repetir)

    override fun onNotificationPosted(sbn: StatusBarNotification) {
        try {
            val n = sbn.notification ?: return
            val extras = n.extras
            val titulo = extras?.getCharSequence(Notification.EXTRA_TITLE)?.toString().orEmpty()
            val texto = (extras?.getCharSequence(Notification.EXTRA_BIG_TEXT)
                ?: extras?.getCharSequence(Notification.EXTRA_TEXT))?.toString().orEmpty()
            val ranking = Ranking()
            val temRanking = currentRanking?.getRanking(sbn.key, ranking) == true
            val importancia = if (temRanking) {
                ranking.importance
            } else {
                NotificationManager.IMPORTANCE_UNSPECIFIED
            }
            val info = try {
                packageManager.getApplicationInfo(sbn.packageName, 0)
            } catch (e: Exception) {
                null
            }
            val app = info?.let { packageManager.getApplicationLabel(it).toString() } ?: sbn.packageName
            val canal = if (temRanking) ranking.channel?.name?.toString() ?: n.channelId else n.channelId
            val duet = FiltroNotificacoes.ehDuet(sbn.packageName, app, canal, titulo)
            val sistema = info != null && (info.flags and ApplicationInfo.FLAG_SYSTEM) != 0 &&
                (info.flags and ApplicationInfo.FLAG_UPDATED_SYSTEM_APP) == 0
            if (FiltroNotificacoes.ignorar(
                    pacote = sbn.packageName, proprioPacote = packageName,
                    emAndamento = sbn.isOngoing || (n.flags and Notification.FLAG_FOREGROUND_SERVICE) != 0,
                    resumoDeGrupo = (n.flags and Notification.FLAG_GROUP_SUMMARY) != 0,
                    // o Duet passa mesmo que o canal seja discreto ou de sistema
                    categoria = if (duet) null else n.category,
                    importancia = if (duet) NotificationManager.IMPORTANCE_UNSPECIFIED else importancia,
                    appDeSistema = sistema && !duet,
                    titulo = titulo, texto = texto,
                )
            ) return
            val item = if (duet) {
                FiltroNotificacoes.montarDuet(app, sbn.packageName, titulo, texto, sbn.postTime)
            } else {
                FiltroNotificacoes.montar(app, sbn.packageName, titulo, texto, sbn.postTime)
            }
            // o mesmo aviso atualizado (ex.: "2 mensagens" → "3 mensagens") com o mesmo conteúdo não repete
            val hash = (item.titulo + "\u0000" + item.texto).hashCode()
            synchronized(ultimas) {
                if (ultimas[sbn.key] == hash) return
                ultimas[sbn.key] = hash
                if (ultimas.size > 100) ultimas.remove(ultimas.keys.first())
            }
            val api = atlas.api
            if (!api.pareado) return
            envio.execute {
                try {
                    api.notificacoes(listOf(item))
                } catch (e: Exception) {
                    Log.i(TAG, "não mandei a notificação ao PC: ${e.message}")
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "notificação ignorada", e)
        }
    }

    override fun onDestroy() {
        envio.shutdown()
        super.onDestroy()
    }

    companion object {
        private const val TAG = "AtlasNotificacoes"

        /** O usuário já deu o "Acesso a notificações" ao Atlas? */
        fun temAcesso(contexto: Context): Boolean {
            val ligados = Settings.Secure.getString(contexto.contentResolver, "enabled_notification_listeners").orEmpty()
            val eu = ComponentName(contexto, LeitorNotificacoes::class.java)
            return ligados.split(':').any { ComponentName.unflattenFromString(it) == eu }
        }

        /** Abre a tela do sistema onde o usuário liga o acesso. */
        fun abrirAjustes(contexto: Context) {
            contexto.startActivity(
                Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            )
        }
    }
}
