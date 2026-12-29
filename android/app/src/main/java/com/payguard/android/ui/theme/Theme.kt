package com.payguard.android.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val PayGuardLightColors = lightColorScheme(
    primary = PgAccent,
    onPrimary = Color.White,
    primaryContainer = PgAccentSoft,
    onPrimaryContainer = PgAccent,
    secondary = PgVerified,
    onSecondary = Color.White,
    secondaryContainer = PgVerifiedSoft,
    onSecondaryContainer = PgVerifiedText,
    tertiary = PgWarn,
    onTertiary = Color.White,
    tertiaryContainer = PgWarnSoft,
    onTertiaryContainer = PgWarnText,
    error = PgDanger,
    onError = Color.White,
    errorContainer = PgDangerSoft,
    onErrorContainer = PgDangerText,
    background = PgCanvas,
    onBackground = PgInk,
    surface = PgSurface,
    onSurface = PgInk,
    surfaceVariant = PgSurfaceSubtle,
    onSurfaceVariant = PgInkSecondary,
    outline = PgBorderStrong,
    outlineVariant = PgBorder,
)

@Composable
fun PayGuardTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = PayGuardLightColors,
        typography = PayGuardTypography,
        content = content,
    )
}
