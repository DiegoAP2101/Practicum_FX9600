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
            if (!source.isReading() || store.totalReadCount() != 6) throw new AssertionError("No llegaron lecturas");
            TagRecord tag = store.snapshot().get(0);
            if (tag.peakRssi != -65 || !tag.pcHex.equals("3000")) throw new AssertionError("Mapeo incorrecto");
            StringBuilder json = new StringBuilder();
            tag.appendJson(json);
            if (!json.toString().contains("\"phaseDeg\":null")) throw new AssertionError("Fase inventada");
            if (!json.toString().contains("\"id\":2,\"rssi\":-52")
                    || !json.toString().contains("\"id\":6,\"rssi\":-65")) {
                throw new AssertionError("Se perdio RSSI por antena para zonas");
            }
            if (source.powerLevels()[2] != 3000 || source.antennaPowers()[6] != 2000)
                throw new AssertionError("Consulta de potencia incorrecta");
            if (source.setAntennaPower(2, 2100) != 2000 || !source.isReading())
                throw new AssertionError("Cambio de potencia incorrecto");
            try { source.setAntennaPower(3, 2000); throw new AssertionError("Antena no habilitada aceptada"); }
            catch (IllegalArgumentException expected) { }
            source.stopReading();
            if (source.isReading()) throw new AssertionError("No se detuvo");
            source.startReading();
            source.stopReading();
        } finally { source.disconnect(); store.csv.stop(); }
        if (source.isConnected()) throw new AssertionError("No se desconecto");
    }
}
