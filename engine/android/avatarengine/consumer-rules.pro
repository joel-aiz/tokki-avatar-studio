# The bindings reach the library through JNA by reflection: an app that shrinks its code (R8) keeps them.
-keep class com.sun.jna.** { *; }
-keep class * implements com.sun.jna.** { *; }
-keep class uniffi.avatar_ffi.** { *; }
