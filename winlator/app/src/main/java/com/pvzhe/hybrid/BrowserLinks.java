package com.pvzhe.hybrid;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.net.Uri;
import android.widget.Toast;

import java.net.URI;
import java.net.URISyntaxException;

/** Forward web navigation only. Never turn a Wine string into an Android intent or file grant. */
public final class BrowserLinks {
    private BrowserLinks() {}

    private static Intent view(Uri uri) {
        return new Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE);
    }

    public static void open(Activity activity, String link) {
        try {
            URI parsed = new URI(link);
            if (!("https".equalsIgnoreCase(parsed.getScheme()) || "http".equalsIgnoreCase(parsed.getScheme()))
                    || parsed.getRawAuthority() == null || parsed.getRawAuthority().contains("@")) return;
        } catch (URISyntaxException ignored) {
            return;
        }
        Uri uri = Uri.parse(link).normalizeScheme();
        if (uri.getHost() == null || uri.getHost().isEmpty()) return;
        Intent intent = view(uri);
        try {
            // Resolve a generic web URL first so a domain-specific app doesn't take over.
            Intent generic = view(Uri.parse(uri.getScheme() + "://example.invalid/"));
            ResolveInfo browser = activity.getPackageManager().resolveActivity(generic, PackageManager.MATCH_DEFAULT_ONLY);
            if (browser != null && browser.activityInfo != null && !"android".equals(browser.activityInfo.packageName))
                intent.setPackage(browser.activityInfo.packageName);
            activity.startActivity(intent);
        } catch (ActivityNotFoundException | SecurityException e) {
            Toast.makeText(activity, "无法打开网页，请检查默认浏览器", Toast.LENGTH_SHORT).show();
        }
    }
}
