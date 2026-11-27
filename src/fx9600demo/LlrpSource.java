package fx9600demo;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;

/** Puente LLRP portable; Python/sllurp controla la lectora, Java conserva los datos. */
public final class LlrpSource implements TagSource {
    private final AppConfig cfg;
    private final TagStore store;
    private volatile Process process;
    private BufferedWriter commands;
    private final BlockingQueue<String> replies = new LinkedBlockingQueue<>();
    private volatile boolean connected, reading;
    private volatile String error = "";

    public LlrpSource(AppConfig cfg, TagStore store) { this.cfg = cfg; this.store = store; }

    public synchronized void connect() throws Exception {
        if (connected) return;
        disconnect();
        replies.clear();
        error = "";
        try {
            Process p = new ProcessBuilder(cfg.bridgePython, "-u", "bridge/llrp_bridge.py",
                    cfg.readerIp, Integer.toString(cfg.readerPort), cfg.readerAntennas,
                    cfg.readerPowerDbm, Double.toString(cfg.readerTimeoutMs / 1000.0))
                    .redirectError(ProcessBuilder.Redirect.INHERIT).start();
            process = p;
            commands = new BufferedWriter(new OutputStreamWriter(p.getOutputStream(), StandardCharsets.UTF_8));
            Thread receiver = new Thread(() -> receive(p), "llrp-bridge");
            receiver.setDaemon(true);
            receiver.start();
            await("READY");
            connected = true;
        } catch (Exception e) { fail(e); throw e; }
    }

    private void receive(Process p) {
        try (BufferedReader in = new BufferedReader(new InputStreamReader(p.getInputStream(), StandardCharsets.UTF_8))) {
            String line;
            while ((line = in.readLine()) != null && process == p) {
                if (line.startsWith("TAG\t")) {
                    String[] f = line.split("\t", -1);
                    if (f.length != 10) throw new IOException("Reporte LLRP invalido");
                    store.record(new TagStore.Read(f[1], "None", Short.parseShort(f[2]),
                            Long.parseLong(f[3]), Short.parseShort(f[4]), Double.NaN,
                            Short.parseShort(f[5]), f[8], f[9], "", "", f[6], f[7]));
                } else {
                    if (line.startsWith("ERROR\t")) throw new IOException(line.substring(6));
                    replies.offer(line);
                }
            }
        } catch (Exception e) {
            if (process == p) error = "Error del puente LLRP: " + e.getMessage();
        } finally {
            if (process == p) {
                connected = false;
                reading = false;
                if (error.isEmpty()) error = "Se cerro la conexion LLRP";
                replies.offer("ERROR\t" + error);
                p.destroy();
            }
        }
    }

    private void await(String expected) throws Exception {
        String reply = replies.poll(cfg.readerTimeoutMs, TimeUnit.MILLISECONDS);
        if (!expected.equals(reply)) {
            throw new IOException(reply == null ? "Tiempo agotado esperando " + expected
                    : reply.replace("ERROR\t", ""));
        }
        if (process == null || !process.isAlive()) throw new IOException("El puente LLRP termino");
    }

    private void send(String command) throws IOException {
        commands.write(command);
        commands.newLine();
        commands.flush();
    }

    private void fail(Exception e) {
        error = e.getMessage();
        disconnect();
    }

    public synchronized void startReading() throws Exception {
        if (reading) return;
        if (!connected) throw new IOException("La lectora no esta conectada");
        try { send("START"); await("STARTED"); reading = true; error = ""; }
        catch (Exception e) { fail(e); throw e; }
    }

    public synchronized void stopReading() throws Exception {
        if (!reading) return;
        try { send("STOP"); await("STOPPED"); reading = false; }
        catch (Exception e) { fail(e); throw e; }
    }

    public synchronized void disconnect() {
        Process p = process;
        process = null;
        connected = false;
        reading = false;
        if (p != null) {
            try {
                send("QUIT");
                if (!p.waitFor(3, TimeUnit.SECONDS)) p.destroy();
                if (!p.waitFor(1, TimeUnit.SECONDS)) p.destroyForcibly();
            } catch (IOException e) { p.destroyForcibly(); }
            catch (InterruptedException e) { p.destroyForcibly(); Thread.currentThread().interrupt(); }
        }
    }

    private String request(String command, String prefix) throws Exception {
        if (!connected) throw new IOException("La lectora no esta conectada");
        try {
            send(command);
            String reply = replies.poll(cfg.readerTimeoutMs, TimeUnit.MILLISECONDS);
            if (reply == null || !reply.startsWith(prefix)) {
                throw new IOException(reply == null ? "Tiempo agotado esperando " + prefix : reply);
            }
            return reply.substring(prefix.length());
        } catch (Exception e) { fail(e); throw e; }
    }

    private static int[] numbers(String reply) {
        return java.util.Arrays.stream(reply.split(",")).mapToInt(Integer::parseInt).toArray();
    }

    public synchronized int[] powerLevels() throws Exception {
        return numbers(request("LEVELS", "LEVELS\t"));
    }

    public synchronized int[] antennaPowers() throws Exception {
        return numbers(request("POWERS", "POWERS\t"));
    }

    public synchronized int setAntennaPower(int antenna, int centiDbm) throws Exception {
        boolean enabled = java.util.Arrays.stream(cfg.readerAntennas.split(","))
                .anyMatch(a -> a.trim().equals(Integer.toString(antenna)));
        if (antenna < 1 || antenna > TagRecord.MAX_ANTENNA || !enabled) {
            throw new IllegalArgumentException("Antena no habilitada en reader.antennas: " + antenna);
        }
        return Integer.parseInt(request("POWER\t" + antenna + "\t" + centiDbm, "POWER\t"));
    }

    public boolean isConnected() { return connected; }
    public boolean isReading() { return reading; }
    public String lastError() { return error; }
    public String description() { return "FX9600 LLRP @ " + cfg.readerIp + ":" + cfg.readerPort; }
}
