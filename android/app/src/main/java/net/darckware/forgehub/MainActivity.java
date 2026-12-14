package net.darckware.forgehub;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ProviderInfo;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Process;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import java.io.ByteArrayInputStream;
import java.util.ArrayList;

public final class MainActivity extends Activity {
    private static final String FORGEHUB_HOST = "forgehub.darckware.net";
    private static final String START_URL = "https://" + FORGEHUB_HOST + "/";
    private static final int SELECT_FILES = 1;
    private WebView webView;
    private ValueCallback<Uri[]> fileSelection;

    @Override
    protected void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        final int bgColor = Color.parseColor("#0b101d");
        FrameLayout container = new FrameLayout(this);
        container.setBackgroundColor(bgColor);
        webView = new WebView(this);
        webView.setBackgroundColor(bgColor);
        container.addView(webView, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(container);

        // Apply system bar / cutout / IME insets to the outer FrameLayout instead of
        // WebView itself: Android's WebView ignores its own view padding when sizing
        // the Chromium viewport, which previously let the status bar cover the top bar.
        container.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                Insets safeArea = insets.getInsets(
                        WindowInsets.Type.systemBars()
                                | WindowInsets.Type.displayCutout()
                                | WindowInsets.Type.ime());
                view.setPadding(safeArea.left, safeArea.top, safeArea.right, safeArea.bottom);
                return WindowInsets.CONSUMED;
            }
            view.setPadding(
                    insets.getSystemWindowInsetLeft(),
                    insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(),
                    insets.getSystemWindowInsetBottom());
            return insets.consumeSystemWindowInsets();
        });
        container.requestApplyInsets();

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            WindowInsetsController controller = getWindow().getInsetsController();
            if (controller != null) {
                controller.setSystemBarsAppearance(
                        0,
                        WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                                | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS);
            }
        }

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setUserAgentString(settings.getUserAgentString() + " ForgeHubAndroid/1");

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (!request.isForMainFrame()) return false;
                Uri url = request.getUrl();
                if (isForgeHub(url)) return false;
                if ("https".equals(url.getScheme()) && request.hasGesture()) {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW, url));
                    } catch (ActivityNotFoundException ignored) {
                        // Keep the ForgeHub view open when there is no external handler.
                    }
                }
                return true;
            }

            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                if (!request.isForMainFrame() || isForgeHub(request.getUrl())) return null;
                return new WebResourceResponse("text/plain", "UTF-8", new ByteArrayInputStream(new byte[0]));
            }

            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                if (!isForgeHub(Uri.parse(url))) {
                    view.stopLoading();
                    view.loadUrl(START_URL);
                }
            }
        });
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> selection,
                    FileChooserParams params) {
                if (view.getUrl() == null || !isForgeHub(Uri.parse(view.getUrl()))) return false;
                if (fileSelection != null) fileSelection.onReceiveValue(null);
                fileSelection = selection;
                try {
                    Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT)
                            .addCategory(Intent.CATEGORY_OPENABLE)
                            .setType("*/*")
                            .putExtra(Intent.EXTRA_ALLOW_MULTIPLE,
                                    params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE);
                    startActivityForResult(picker, SELECT_FILES);
                } catch (ActivityNotFoundException ignored) {
                    fileSelection = null;
                    selection.onReceiveValue(null);
                }
                return true;
            }
        });

        if (savedState == null || webView.restoreState(savedState) == null) webView.loadUrl(START_URL);
    }

    private static boolean isForgeHub(Uri url) {
        return "https".equals(url.getScheme()) && FORGEHUB_HOST.equalsIgnoreCase(url.getHost())
                && (url.getPort() == -1 || url.getPort() == 443);
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        webView.saveState(state);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == SELECT_FILES && fileSelection != null) {
            ValueCallback<Uri[]> selection = fileSelection;
            fileSelection = null;
            selection.onReceiveValue(selectedDocuments(resultCode, data));
        }
    }

    private Uri[] selectedDocuments(int resultCode, Intent data) {
        if (resultCode != RESULT_OK || data == null || webView.getUrl() == null
                || !isForgeHub(Uri.parse(webView.getUrl()))) return null;
        ArrayList<Uri> uris = new ArrayList<>();
        if (data.getClipData() == null) {
            if (isReadableDocument(data.getData())) uris.add(data.getData());
        } else {
            for (int index = 0; index < data.getClipData().getItemCount(); index++) {
                Uri uri = data.getClipData().getItemAt(index).getUri();
                if (isReadableDocument(uri)) uris.add(uri);
            }
        }
        return uris.isEmpty() ? null : uris.toArray(new Uri[0]);
    }

    private boolean isReadableDocument(Uri uri) {
        if (uri == null || !"content".equals(uri.getScheme()) || uri.getAuthority() == null) return false;
        ProviderInfo provider = getPackageManager().resolveContentProvider(uri.getAuthority(), 0);
        return provider != null && provider.applicationInfo.uid != Process.myUid()
                && checkUriPermission(uri, Process.myPid(), Process.myUid(),
                        Intent.FLAG_GRANT_READ_URI_PERMISSION) == PackageManager.PERMISSION_GRANTED;
    }

    @Override
    public void onBackPressed() {
        if (webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }
}
