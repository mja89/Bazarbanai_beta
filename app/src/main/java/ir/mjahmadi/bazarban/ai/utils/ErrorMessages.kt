package ir.mjahmadi.bazarban.ai.utils

import java.io.IOException
import java.net.ConnectException
import java.net.SocketException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import javax.net.ssl.SSLException

object ErrorMessages {
    fun from(e: Throwable?): String {
        return when (e) {
            is UnknownHostException -> "اتصال اینترنت برقرار نیست"
            is SocketTimeoutException -> "پاسخی از سرور در زمان مقرر دریافت نشد"
            is ConnectException -> "اتصال به سرور برقرار نشد"
            is SSLException -> "ارتباط امن با سرور برقرار نشد"
            is SocketException -> "ارتباط با سرور قطع شد"
            is IOException -> "خطا در ارتباط با سرور"
            null -> "خطای نامشخص"
            else -> e.message?.takeIf { it.isNotBlank() } ?: "خطایی در دریافت اطلاعات رخ داد"
        }
    }
}
