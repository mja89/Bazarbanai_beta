package ir.mjahmadi.bazarban.ai.ui

interface Refreshable {
    fun refresh(onDone: () -> Unit = {})
}
