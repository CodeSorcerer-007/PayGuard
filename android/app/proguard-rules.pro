# Keep kotlinx.serialization serializers
-keepattributes *Annotation*, InnerClasses
-dontnote kotlinx.serialization.AnnotationsKt
-keepclassmembers class kotlinx.serialization.json.** { *** Companion; }
-keepclasseswithmembers class kotlinx.serialization.json.** { kotlinx.serialization.KSerializer serializer(...); }
-keep,includedescriptorclasses class com.payguard.android.model.**$$serializer { *; }
-keepclassmembers class com.payguard.android.model.** { *** Companion; }
-keepclasseswithmembers class com.payguard.android.model.** { kotlinx.serialization.KSerializer serializer(...); }

# BouncyCastle Ed25519 provider
-dontwarn org.bouncycastle.**
-keep class org.bouncycastle.crypto.** { *; }
