package br.atlas.assistente.celular

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat

object Notificacoes {
    const val CANAL_AVISOS = "avisos"
    const val CANAL_SERVICO = "servico"
    const val ID_SERVICO = 1
    private var proximoId = 100

    fun criarCanais(contexto: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val nm = contexto.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CANAL_AVISOS, "Avisos do Atlas", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Alarmes e lembretes que o Atlas manda do PC"
                enableVibration(true)
            }
        )
        nm.createNotificationChannel(
            NotificationChannel(CANAL_SERVICO, "Conexão com o PC", NotificationManager.IMPORTANCE_MIN).apply {
                description = "Aparece enquanto os avisos em segundo plano estão ligados"
                setShowBadge(false)
            }
        )
    }

    private fun abrirApp(contexto: Context): PendingIntent = PendingIntent.getActivity(
        contexto, 0,
        Intent(contexto, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )

    fun servico(contexto: Context, texto: String): Notification =
        NotificationCompat.Builder(contexto, CANAL_SERVICO)
            .setSmallIcon(R.drawable.ic_notificacao)
            .setContentTitle("Atlas")
            .setContentText(texto)
            .setColor(0xFFFFB6D5.toInt())
            .setOngoing(true)
            .setSilent(true)
            .setContentIntent(abrirApp(contexto))
            .build()

    fun aviso(contexto: Context, texto: String) {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(contexto, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) return
        val n = NotificationCompat.Builder(contexto, CANAL_AVISOS)
            .setSmallIcon(R.drawable.ic_notificacao)
            .setContentTitle("Atlas")
            .setContentText(texto)
            .setStyle(NotificationCompat.BigTextStyle().bigText(texto))
            .setColor(0xFFFFB6D5.toInt())
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setAutoCancel(true)
            .setContentIntent(abrirApp(contexto))
            .build()
        try {
            NotificationManagerCompat.from(contexto).notify(proximoId++, n)
        } catch (e: SecurityException) {
            // sem permissão de notificação: o aviso ainda aparece na tela e no relógio
        }
    }
}
