package app;

/** A store of items. */
@Entity
public class Store {
    public static final int LIMIT = 3;
    public String name;
    protected String tag;
    /** Get one item. */
    public String get(String key) { return key; }
}
