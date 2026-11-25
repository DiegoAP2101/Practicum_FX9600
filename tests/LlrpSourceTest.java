package fx9600demo;
import java.nio.file.Path;

public final class LlrpSourceTest {
    public static void main(String[] args) throws Exception {
        AppConfig cfg = AppConfig.load(Path.of("config.properties"), false);
        TagStore store = new TagStore();
        LlrpSource source = new LlrpSource(cfg, store);
        try {
            if (args.length > 0 && args[0].equals("failure")) {
                try { source.connect(); throw new AssertionError("Debio fallar"); }
                catch (java.io.IOException expected) {
                    if (source.isConnected()) throw new AssertionError("Conexion falsa");
                    return;
                }
            }
            source.connect();
            store.csv.start();
            source.startReading();
            if (!source.isReading() || store.totalReadCount() != 3) throw new AssertionError("No llegaron lecturas");
            TagRecord tag = store.snapshot().get(0);
            if (tag.peakRssi != -52 || !tag.pcHex.equals("3000")) throw new AssertionError("Mapeo incorrecto");
            StringBuilder json = new StringBuilder();
            tag.appendJson(json);
            if (!json.toString().contains("\"phaseDeg\":null")) throw new AssertionError("Fase inventada");
            source.stopReading();
            if (source.isReading()) throw new AssertionError("No se detuvo");
            source.startReading();
            source.stopReading();
        } finally { source.disconnect(); store.csv.stop(); }
        if (source.isConnected()) throw new AssertionError("No se desconecto");
    }
}
