.class public abstract Lcom/square_enix/FFT_Android/ObbMountController;
.super Landroid/os/storage/OnObbStateChangeListener;
.source "ObbMountController.java"

# interfaces
.implements Ljava/lang/Runnable;


# static fields
.field static final CALLBACK_TIMEOUT:I = -0x2

.field private static final CALLBACK_TIMEOUT_MS:J = 0x3a98L

.field private static final IDLE:I = 0x0

.field private static final MAX_PATH_ATTEMPTS:I = 0x5

.field static final MISSING_FILE:I = -0x1

.field private static final PATH_RETRY_MS:J = 0xfaL

.field static final PATH_UNAVAILABLE:I = -0x3

.field private static final RESOLVING:I = 0x2

.field private static final TAG:Ljava/lang/String; = "FFT_OBB"

.field private static final TERMINAL:I = 0x3

.field private static final WAITING:I = 0x1


# instance fields
.field private final activity:Landroid/app/Activity;

.field private attempts:I

.field private final handler:Landroid/os/Handler;

.field private phase:I

.field private rawPath:Ljava/lang/String;

.field private storage:Landroid/os/storage/StorageManager;


# direct methods
.method protected constructor <init>(Landroid/app/Activity;)V
    .locals 1

    .line 29
    invoke-direct {p0}, Landroid/os/storage/OnObbStateChangeListener;-><init>()V

    .line 30
    iput-object p1, p0, Lcom/square_enix/FFT_Android/ObbMountController;->activity:Landroid/app/Activity;

    .line 31
    new-instance p1, Landroid/os/Handler;

    invoke-static {}, Landroid/os/Looper;->getMainLooper()Landroid/os/Looper;

    move-result-object v0

    invoke-direct {p1, v0}, Landroid/os/Handler;-><init>(Landroid/os/Looper;)V

    iput-object p1, p0, Lcom/square_enix/FFT_Android/ObbMountController;->handler:Landroid/os/Handler;

    return-void
.end method

.method private beginPathLookup()V
    .locals 1

    .line 103
    iget-object v0, p0, Lcom/square_enix/FFT_Android/ObbMountController;->handler:Landroid/os/Handler;

    invoke-virtual {v0, p0}, Landroid/os/Handler;->removeCallbacks(Ljava/lang/Runnable;)V

    const/4 v0, 0x2

    .line 104
    iput v0, p0, Lcom/square_enix/FFT_Android/ObbMountController;->phase:I

    .line 105
    invoke-virtual {p0}, Lcom/square_enix/FFT_Android/ObbMountController;->run()V

    return-void
.end method

.method private fail(I)V
    .locals 2

    .line 150
    iget v0, p0, Lcom/square_enix/FFT_Android/ObbMountController;->phase:I

    const/4 v1, 0x3

    if-eq v0, v1, :cond_26

    invoke-direct {p0}, Lcom/square_enix/FFT_Android/ObbMountController;->stopIfFinishing()Z

    move-result v0

    if-eqz v0, :cond_c

    goto :goto_26

    .line 151
    :cond_c
    invoke-virtual {p0}, Lcom/square_enix/FFT_Android/ObbMountController;->cancel()V

    .line 152
    new-instance v0, Ljava/lang/StringBuilder;

    const-string v1, "OBB mount failed, state="

    invoke-direct {v0, v1}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    invoke-virtual {v0, p1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v0

    invoke-virtual {v0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v0

    const-string v1, "FFT_OBB"

    invoke-static {v1, v0}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;)I

    .line 153
    invoke-virtual {p0, p1}, Lcom/square_enix/FFT_Android/ObbMountController;->onMountFailed(I)V

    :cond_26
    :goto_26
    return-void
.end method

.method private stopIfFinishing()Z
    .locals 1

    .line 144
    iget-object v0, p0, Lcom/square_enix/FFT_Android/ObbMountController;->activity:Landroid/app/Activity;

    invoke-virtual {v0}, Landroid/app/Activity;->isFinishing()Z

    move-result v0

    if-nez v0, :cond_a

    const/4 v0, 0x0

    return v0

    .line 145
    :cond_a
    invoke-virtual {p0}, Lcom/square_enix/FFT_Android/ObbMountController;->cancel()V

    const/4 v0, 0x1

    return v0
.end method


# virtual methods
.method public final cancel()V
    .locals 1

    const/4 v0, 0x3

    .line 139
    iput v0, p0, Lcom/square_enix/FFT_Android/ObbMountController;->phase:I

    .line 140
    iget-object v0, p0, Lcom/square_enix/FFT_Android/ObbMountController;->handler:Landroid/os/Handler;

    invoke-virtual {v0, p0}, Landroid/os/Handler;->removeCallbacks(Ljava/lang/Runnable;)V

    return-void
.end method

.method protected abstract onMountFailed(I)V
.end method

.method public final onObbStateChange(Ljava/lang/String;I)V
    .locals 3

    .line 93
    iget v0, p0, Lcom/square_enix/FFT_Android/ObbMountController;->phase:I

    const/4 v1, 0x1

    if-eq v0, v1, :cond_8

    const/4 v2, 0x2

    if-ne v0, v2, :cond_29

    :cond_8
    invoke-direct {p0}, Lcom/square_enix/FFT_Android/ObbMountController;->stopIfFinishing()Z

    move-result v0

    if-nez v0, :cond_29

    .line 94
    iget-object v0, p0, Lcom/square_enix/FFT_Android/ObbMountController;->rawPath:Ljava/lang/String;

    invoke-virtual {v0, p1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result p1

    if-nez p1, :cond_17

    goto :goto_29

    :cond_17
    if-eq p2, v1, :cond_22

    const/16 p1, 0x18

    if-ne p2, p1, :cond_1e

    goto :goto_22

    .line 98
    :cond_1e
    invoke-direct {p0, p2}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    goto :goto_29

    .line 96
    :cond_22
    :goto_22
    iget p1, p0, Lcom/square_enix/FFT_Android/ObbMountController;->phase:I

    if-ne p1, v1, :cond_29

    invoke-direct {p0}, Lcom/square_enix/FFT_Android/ObbMountController;->beginPathLookup()V

    :cond_29
    :goto_29
    return-void
.end method

.method protected abstract onPathReady(Ljava/lang/String;)V
.end method

.method public final run()V
    .locals 5

    .line 110
    const-string v0, "FFT_OBB"

    invoke-direct {p0}, Lcom/square_enix/FFT_Android/ObbMountController;->stopIfFinishing()Z

    move-result v1

    if-eqz v1, :cond_9

    return-void

    .line 111
    :cond_9
    iget v1, p0, Lcom/square_enix/FFT_Android/ObbMountController;->phase:I

    const/4 v2, 0x1

    if-ne v1, v2, :cond_13

    const/4 v0, -0x2

    .line 112
    invoke-direct {p0, v0}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    return-void

    :cond_13
    const/4 v3, 0x2

    if-eq v1, v3, :cond_17

    return-void

    .line 117
    :cond_17
    iget v1, p0, Lcom/square_enix/FFT_Android/ObbMountController;->attempts:I

    add-int/2addr v1, v2

    iput v1, p0, Lcom/square_enix/FFT_Android/ObbMountController;->attempts:I

    .line 120
    :try_start_1c
    iget-object v1, p0, Lcom/square_enix/FFT_Android/ObbMountController;->storage:Landroid/os/storage/StorageManager;

    iget-object v3, p0, Lcom/square_enix/FFT_Android/ObbMountController;->rawPath:Ljava/lang/String;

    invoke-virtual {v1, v3}, Landroid/os/storage/StorageManager;->getMountedObbPath(Ljava/lang/String;)Ljava/lang/String;

    move-result-object v1
    :try_end_24
    .catch Ljava/lang/SecurityException; {:try_start_1c .. :try_end_24} :catch_93
    .catch Ljava/lang/RuntimeException; {:try_start_1c .. :try_end_24} :catch_25

    goto :goto_4d

    :catch_25
    move-exception v1

    .line 126
    new-instance v3, Ljava/lang/StringBuilder;

    const-string v4, "OBB path lookup failed ("

    invoke-direct {v3, v4}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    iget v4, p0, Lcom/square_enix/FFT_Android/ObbMountController;->attempts:I

    invoke-virtual {v3, v4}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v3

    const-string v4, "): "

    invoke-virtual {v3, v4}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v3

    invoke-virtual {v1}, Ljava/lang/Object;->getClass()Ljava/lang/Class;

    move-result-object v1

    invoke-virtual {v1}, Ljava/lang/Class;->getSimpleName()Ljava/lang/String;

    move-result-object v1

    invoke-virtual {v3, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v1

    invoke-static {v0, v1}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;)I

    const/4 v1, 0x0

    :goto_4d
    if-eqz v1, :cond_7f

    .line 128
    invoke-virtual {v1}, Ljava/lang/String;->length()I

    move-result v3

    if-le v3, v2, :cond_7f

    const-string v2, "/"

    invoke-virtual {v1, v2}, Ljava/lang/String;->startsWith(Ljava/lang/String;)Z

    move-result v2

    if-eqz v2, :cond_7f

    const/4 v2, 0x0

    .line 129
    invoke-virtual {v1, v2}, Ljava/lang/String;->indexOf(I)I

    move-result v2

    if-gez v2, :cond_7f

    .line 130
    invoke-virtual {p0}, Lcom/square_enix/FFT_Android/ObbMountController;->cancel()V

    .line 131
    new-instance v2, Ljava/lang/StringBuilder;

    const-string v3, "OBB path ready, attempt "

    invoke-direct {v2, v3}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    iget v3, p0, Lcom/square_enix/FFT_Android/ObbMountController;->attempts:I

    invoke-virtual {v2, v3}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v2

    invoke-virtual {v2}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v2

    invoke-static {v0, v2}, Landroid/util/Log;->i(Ljava/lang/String;Ljava/lang/String;)I

    .line 132
    invoke-virtual {p0, v1}, Lcom/square_enix/FFT_Android/ObbMountController;->onPathReady(Ljava/lang/String;)V

    goto :goto_92

    .line 133
    :cond_7f
    iget v0, p0, Lcom/square_enix/FFT_Android/ObbMountController;->attempts:I

    const/4 v1, 0x5

    if-ge v0, v1, :cond_8e

    iget-object v0, p0, Lcom/square_enix/FFT_Android/ObbMountController;->handler:Landroid/os/Handler;

    const-wide/16 v1, 0xfa

    invoke-virtual {v0, p0, v1, v2}, Landroid/os/Handler;->postDelayed(Ljava/lang/Runnable;J)Z

    move-result v0

    if-nez v0, :cond_92

    :cond_8e
    const/4 v0, -0x3

    .line 134
    invoke-direct {p0, v0}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    :cond_92
    :goto_92
    return-void

    :catch_93
    const/16 v0, 0x19

    .line 122
    invoke-direct {p0, v0}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    return-void
.end method

.method public final start(Ljava/lang/String;)V
    .locals 6

    .line 38
    const-string v0, "FFT_OBB"

    iget v1, p0, Lcom/square_enix/FFT_Android/ObbMountController;->phase:I

    if-nez v1, :cond_c1

    invoke-direct {p0}, Lcom/square_enix/FFT_Android/ObbMountController;->stopIfFinishing()Z

    move-result v1

    if-eqz v1, :cond_e

    goto/16 :goto_c1

    :cond_e
    if-eqz p1, :cond_bd

    const/16 v1, 0x19

    .line 41
    :try_start_12
    invoke-virtual {p1}, Ljava/lang/String;->isEmpty()Z

    move-result v2

    if-nez v2, :cond_bd

    new-instance v2, Ljava/io/File;

    invoke-direct {v2, p1}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-virtual {v2}, Ljava/io/File;->isFile()Z

    move-result v2
    :try_end_21
    .catch Ljava/lang/SecurityException; {:try_start_12 .. :try_end_21} :catch_b9

    if-eqz v2, :cond_bd

    .line 50
    iput-object p1, p0, Lcom/square_enix/FFT_Android/ObbMountController;->rawPath:Ljava/lang/String;

    const/16 p1, 0x14

    .line 54
    :try_start_27
    iget-object v2, p0, Lcom/square_enix/FFT_Android/ObbMountController;->activity:Landroid/app/Activity;

    const-string v3, "storage"

    invoke-virtual {v2, v3}, Landroid/app/Activity;->getSystemService(Ljava/lang/String;)Ljava/lang/Object;

    move-result-object v2

    check-cast v2, Landroid/os/storage/StorageManager;

    iput-object v2, p0, Lcom/square_enix/FFT_Android/ObbMountController;->storage:Landroid/os/storage/StorageManager;

    const/4 v3, 0x1

    if-eqz v2, :cond_40

    .line 55
    iget-object v4, p0, Lcom/square_enix/FFT_Android/ObbMountController;->rawPath:Ljava/lang/String;

    invoke-virtual {v2, v4}, Landroid/os/storage/StorageManager;->isObbMounted(Ljava/lang/String;)Z

    move-result v2
    :try_end_3c
    .catch Ljava/lang/SecurityException; {:try_start_27 .. :try_end_3c} :catch_b5
    .catch Ljava/lang/RuntimeException; {:try_start_27 .. :try_end_3c} :catch_96

    if-eqz v2, :cond_40

    const/4 v2, 0x1

    goto :goto_41

    :cond_40
    const/4 v2, 0x0

    .line 64
    :goto_41
    iget-object v4, p0, Lcom/square_enix/FFT_Android/ObbMountController;->storage:Landroid/os/storage/StorageManager;

    if-nez v4, :cond_49

    .line 65
    invoke-direct {p0, p1}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    return-void

    :cond_49
    if-eqz v2, :cond_4f

    .line 69
    invoke-direct {p0}, Lcom/square_enix/FFT_Android/ObbMountController;->beginPathLookup()V

    return-void

    .line 73
    :cond_4f
    iput v3, p0, Lcom/square_enix/FFT_Android/ObbMountController;->phase:I

    .line 76
    :try_start_51
    iget-object v2, p0, Lcom/square_enix/FFT_Android/ObbMountController;->rawPath:Ljava/lang/String;

    const/4 v5, 0x0

    invoke-virtual {v4, v2, v5, p0}, Landroid/os/storage/StorageManager;->mountObb(Ljava/lang/String;Ljava/lang/String;Landroid/os/storage/OnObbStateChangeListener;)Z

    move-result p1
    :try_end_58
    .catch Ljava/lang/SecurityException; {:try_start_51 .. :try_end_58} :catch_92
    .catch Ljava/lang/RuntimeException; {:try_start_51 .. :try_end_58} :catch_73

    .line 85
    iget v0, p0, Lcom/square_enix/FFT_Android/ObbMountController;->phase:I

    if-ne v0, v3, :cond_72

    if-nez p1, :cond_64

    const/16 p1, 0x15

    .line 86
    invoke-direct {p0, p1}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    goto :goto_72

    .line 87
    :cond_64
    iget-object p1, p0, Lcom/square_enix/FFT_Android/ObbMountController;->handler:Landroid/os/Handler;

    const-wide/16 v0, 0x3a98

    invoke-virtual {p1, p0, v0, v1}, Landroid/os/Handler;->postDelayed(Ljava/lang/Runnable;J)Z

    move-result p1

    if-nez p1, :cond_72

    const/4 p1, -0x2

    invoke-direct {p0, p1}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    :cond_72
    :goto_72
    return-void

    :catch_73
    move-exception v1

    .line 81
    new-instance v2, Ljava/lang/StringBuilder;

    const-string v3, "Cannot request OBB mount: "

    invoke-direct {v2, v3}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    invoke-virtual {v1}, Ljava/lang/Object;->getClass()Ljava/lang/Class;

    move-result-object v1

    invoke-virtual {v1}, Ljava/lang/Class;->getSimpleName()Ljava/lang/String;

    move-result-object v1

    invoke-virtual {v2, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v1

    invoke-static {v0, v1}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;)I

    .line 82
    invoke-direct {p0, p1}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    return-void

    .line 78
    :catch_92
    invoke-direct {p0, v1}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    return-void

    :catch_96
    move-exception v1

    .line 60
    new-instance v2, Ljava/lang/StringBuilder;

    const-string v3, "Cannot inspect OBB: "

    invoke-direct {v2, v3}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    invoke-virtual {v1}, Ljava/lang/Object;->getClass()Ljava/lang/Class;

    move-result-object v1

    invoke-virtual {v1}, Ljava/lang/Class;->getSimpleName()Ljava/lang/String;

    move-result-object v1

    invoke-virtual {v2, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object v1

    invoke-static {v0, v1}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;)I

    .line 61
    invoke-direct {p0, p1}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    return-void

    .line 57
    :catch_b5
    invoke-direct {p0, v1}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    return-void

    .line 43
    :catch_b9
    invoke-direct {p0, v1}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    return-void

    :cond_bd
    const/4 p1, -0x1

    .line 47
    invoke-direct {p0, p1}, Lcom/square_enix/FFT_Android/ObbMountController;->fail(I)V

    :cond_c1
    :goto_c1
    return-void
.end method
