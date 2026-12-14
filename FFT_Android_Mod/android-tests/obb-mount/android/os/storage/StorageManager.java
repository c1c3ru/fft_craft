package android.os.storage;

import java.util.ArrayList;
import java.util.List;

public final class StorageManager {
    public boolean mounted;
    public boolean accepting = true;
    public int mounts, lookups;
    public RuntimeException requestError;
    public OnObbStateChangeListener listener;
    public final List<Object> responses = new ArrayList<>();

    public boolean isObbMounted(String path) { return mounted; }
    public boolean mountObb(String path, String key, OnObbStateChangeListener callback) {
        ++mounts;
        if (requestError != null) throw requestError;
        listener = callback;
        return accepting;
    }
    public String getMountedObbPath(String path) {
        Object result = lookups < responses.size() ? responses.get(lookups) : null;
        ++lookups;
        if (result instanceof RuntimeException) throw (RuntimeException) result;
        return (String) result;
    }
}
