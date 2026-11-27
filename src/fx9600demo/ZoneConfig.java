package fx9600demo;

import java.io.*;
import java.nio.file.*;
import java.util.Properties;

/** Configuracion compartida por la web local y todos los consumidores de /api/tags. */
final class ZoneConfig {
    final double windowSec;
    private final int[] zones, minimums;
    final boolean configured;
    ZoneConfig(Properties p, boolean configured) {
        this.configured = configured;
        windowSec = Double.parseDouble(p.getProperty("windowSec", "3"));
        if (!Double.isFinite(windowSec) || windowSec <= 0 || windowSec > 86400)
            throw new IllegalArgumentException("Ventana invalida (0 a 86400 segundos)");
        int[] defaults = {0,1,2,1,2,2,3,2,3};
        zones = new int[9]; minimums = new int[9];
        for (int a=1;a<=8;a++) {
            zones[a] = Integer.parseInt(p.getProperty("zone"+a, ""+defaults[a]));
            minimums[a] = Integer.parseInt(p.getProperty("min"+a, "-70"));
            if (zones[a]<0 || zones[a]>3 || minimums[a]<-100 || minimums[a]>0)
                throw new IllegalArgumentException("Zona o RSSI invalido para antena " + a);
        }
    }
    int zone(int antenna) { return zones[antenna]; }
    int minimum(int antenna) { return minimums[antenna]; }
    static ZoneConfig load(Path path) throws IOException {
        Properties p = new Properties();
        if (Files.exists(path)) try (Reader r = Files.newBufferedReader(path)) { p.load(r); }
        return new ZoneConfig(p, Files.exists(path));
    }
    void save(Path path) throws IOException {
        Properties p = new Properties(); p.setProperty("windowSec", ""+windowSec);
        for (int a=1;a<=8;a++) { p.setProperty("zone"+a,""+zones[a]);p.setProperty("min"+a,""+minimums[a]); }
        Path tmp = Files.createTempFile(path.toAbsolutePath().getParent(), "zones-", ".tmp");
        try {
            try (Writer w = Files.newBufferedWriter(tmp)) { p.store(w,"Configuracion de zonas local"); }
            Files.move(tmp,path,StandardCopyOption.REPLACE_EXISTING);
        } finally { Files.deleteIfExists(tmp); }
    }
    String json() {
        StringBuilder sb = new StringBuilder("{\"configured\":"+configured+",\"windowSec\":"+windowSec+",\"ant\":{");
        for (int a=1;a<=8;a++) {
            if(a>1)sb.append(',');
            sb.append('"').append(a).append("\":{\"zone\":").append(zones[a]).append(",\"min\":").append(minimums[a]).append('}');
        }
        return sb.append("}}").toString();
    }
}
