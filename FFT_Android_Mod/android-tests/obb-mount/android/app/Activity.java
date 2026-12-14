package android.app;
public class Activity {
    public Object storage;
    public boolean finishing;
    public Object getSystemService(String name) {
        if (!"storage".equals(name)) throw new AssertionError(name);
        return storage;
    }
    public boolean isFinishing() { return finishing; }
}
