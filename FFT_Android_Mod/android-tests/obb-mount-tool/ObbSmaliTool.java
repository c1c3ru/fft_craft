import brut.androlib.src.SmaliBuilder;
import com.android.tools.smali.baksmali.Baksmali;
import com.android.tools.smali.baksmali.BaksmaliOptions;
import com.android.tools.smali.dexlib2.Opcodes;
import com.android.tools.smali.dexlib2.dexbacked.DexBackedDexFile;
import com.android.tools.smali.dexlib2.writer.builder.DexBuilder;
import com.android.tools.smali.dexlib2.writer.io.FileDataStore;
import java.io.File;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Iterator;
import java.util.stream.Stream;

/** Tiny CLI around the Smali library already bundled by Apktool 2.11.1. */
public final class ObbSmaliTool {
    public static void main(String[] args) throws Exception {
        Opcodes api = new Opcodes(14, -1);
        File input = new File(args[1]);
        File output = new File(args[2]);
        if ("disassemble".equals(args[0])) {
            BaksmaliOptions options = new BaksmaliOptions();
            options.localsDirective = true;
            DexBackedDexFile dexFile = new DexBackedDexFile(api, Files.readAllBytes(input.toPath()), 0);
            Baksmali.disassembleDexFile(dexFile, output, 1, options);
        } else if ("assemble".equals(args[0])) {
            SmaliBuilder builder = new SmaliBuilder(input, 14);
            DexBuilder dex = new DexBuilder(api);
            try (Stream<Path> files = Files.walk(input.toPath())) {
                Iterator<Path> paths = files.filter(p -> p.toString().endsWith(".smali"))
                                           .sorted().iterator();
                while (paths.hasNext()) {
                    builder.buildFile(input.toPath().relativize(paths.next()).toString(), dex);
                }
            }
            dex.writeTo(new FileDataStore(output));
        } else {
            throw new IllegalArgumentException(args[0]);
        }
    }
}
