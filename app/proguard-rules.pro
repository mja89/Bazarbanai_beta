# Add project specific ProGuard rules here.
# You can control the set of applied configuration files using the
# proguardFiles setting in build.gradle.
#
# For more details, see
#   http://developer.android.com/guide/developing/tools/proguard.html

# If your project uses WebView with JS, uncomment the following
# and specify the fully qualified class name to the JavaScript interface
# class:
#-keepclassmembers class fqcn.of.javascript.interface.for.webview {
#   public *;
#}

# Uncomment this to preserve the line number information for
# debugging stack traces.
#-keepattributes SourceFile,LineNumberTable

# If you keep the line number information, uncomment this to
# hide the original source file name.
#-renamesourcefileattribute SourceFile

-keepattributes *Annotation*
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
-keep class ir.mjahmadi.bazarban.ai.ui.signal.SignalChartFragment$ChartBridge { *; }
-keepclassmembers class ir.mjahmadi.bazarban.ai.ui.signal.SignalChartFragment$ChartBridge {
    public void saveDrawings(java.lang.String, java.lang.String);
    public void requestMore(java.lang.String);
    public void loadMoreStopped();
    public void showToast(java.lang.String);
    public void onChartError(java.lang.String);
    public void onChartReady();
    public void onDataUpdated();
    public java.lang.String getPendingInitJson();
}

