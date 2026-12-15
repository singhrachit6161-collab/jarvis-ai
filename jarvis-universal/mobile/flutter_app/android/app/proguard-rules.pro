# ONNX Runtime ("Hey JARVIS" wake word): its native code finds these Java classes, fields and
# methods by name, so the release build must not remove or rename them.
-keep class ai.onnxruntime.** { *; }
-keepclasseswithmembernames class * { native <methods>; }
