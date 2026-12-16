package ir.mjahmadi.bazarban.ai.utils

enum class MessageType { SUCCESS, ERROR, INFO }

data class UiMessage(val text: String, val type: MessageType)
