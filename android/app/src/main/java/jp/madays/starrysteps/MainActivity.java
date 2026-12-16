package jp.madays.starrysteps;

import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        applySystemBarInsets();
    }

    /* Android shell fix (2026-12-14, shared standard for all MADAYS
       titles): targetSdk 35+ forces edge-to-edge, so the WebView draws
       under the status and navigation bars and the game's top/bottom
       buttons end up untappable (Pixel 9a report). Move the whole
       content view inside the system-bar insets via margins. Applied
       only when the window is actually edge-to-edge; on older Android
       the window already fits inside the bars, so nothing changes.
       NOTE: WindowCompat has no getDecorFitsSystemWindows() in any
       androidx.core version (only the setter exists), so the
       edge-to-edge state is detected by API level: every MADAYS title
       targets SDK 36, and Android 15 (API 35)+ forces edge-to-edge for
       apps targeting 35+. */
    private void applySystemBarInsets() {
        if (Build.VERSION.SDK_INT < 35) return;
        final View content = findViewById(android.R.id.content);
        if (content == null) return;
        ViewCompat.setOnApplyWindowInsetsListener(content, (v, windowInsets) -> {
            Insets bars = windowInsets.getInsets(WindowInsetsCompat.Type.systemBars());
            ViewGroup.LayoutParams lp = v.getLayoutParams();
            if (lp instanceof ViewGroup.MarginLayoutParams) {
                ViewGroup.MarginLayoutParams mlp = (ViewGroup.MarginLayoutParams) lp;
                mlp.setMargins(bars.left, bars.top, bars.right, bars.bottom);
                v.setLayoutParams(mlp);
            }
            return WindowInsetsCompat.CONSUMED;
        });
        ViewCompat.requestApplyInsets(content);
    }
}
