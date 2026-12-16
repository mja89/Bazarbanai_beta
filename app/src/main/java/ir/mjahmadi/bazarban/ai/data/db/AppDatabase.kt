package ir.mjahmadi.bazarban.ai.data.db

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase
import ir.mjahmadi.bazarban.ai.data.db.entity.*

@Database(
    entities = [
        IranMarketEntity::class,
        CryptoMarketEntity::class,
        CryptoEntity::class,
        ForexEntity::class,
        CurrencyEntity::class,
        StockEntity::class,
        SignalEntity::class,
        SmartAnalysisEntity::class,
        VipStatusEntity::class,
        SyncMetaEntity::class,
        MessageEntity::class
    ],
    version = 9,
    exportSchema = false
)
abstract class AppDatabase : RoomDatabase() {

    abstract fun dao(): AppDao

    companion object {

        /** نسخه ۲: ستون‌های جدید جدول signal (چرخه حیات جدید سیگنال) */
        private val MIGRATION_1_2 = object : Migration(1, 2) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE signal ADD COLUMN activatedAt INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE signal ADD COLUMN emergencyAt INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE signal ADD COLUMN tp1HitAt INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE signal ADD COLUMN closedAt INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE signal ADD COLUMN closedPrice REAL NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE signal ADD COLUMN resultPnl REAL")
                // وضعیت قدیمی فیل → منقضی
                db.execSQL("UPDATE signal SET status='EXPIRED' WHERE status='CANCELLED'")
                // سیگنال‌های بسته‌شدهٔ قدیمی را بسته علامت‌گذاری کن تا در لیست فعال ظاهر نشوند
                db.execSQL(
                    "UPDATE signal SET closedAt=timestamp WHERE status IN ('TP1_HIT','TP2_HIT','SL_HIT','EXPIRED') AND (closedAt IS NULL OR closedAt=0)"
                )
            }
        }

        /** نسخه ۳: ستون‌های جدید تحلیل هوشمند (سنتیمنت + پوزیشن) */
        private val MIGRATION_2_3 = object : Migration(2, 3) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE smart_analysis ADD COLUMN sentimentScore REAL NOT NULL DEFAULT 0.0")
                db.execSQL("ALTER TABLE smart_analysis ADD COLUMN sentimentLabel TEXT NOT NULL DEFAULT ''")
                db.execSQL("ALTER TABLE smart_analysis ADD COLUMN positionJson TEXT NOT NULL DEFAULT '{}'")
            }
        }

        /** نسخه ۴: ستون‌های تایم‌فریم و قیمت فعلی در جدول signal */
        private val MIGRATION_3_4 = object : Migration(3, 4) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE signal ADD COLUMN timeframe TEXT NOT NULL DEFAULT ''")
                db.execSQL("ALTER TABLE signal ADD COLUMN marketPrice REAL NOT NULL DEFAULT 0")
            }
        }

        /** نسخه ۵: درصد تخصیص سبد سیگنال */
        private val MIGRATION_4_5 = object : Migration(4, 5) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE signal ADD COLUMN sizePct REAL NOT NULL DEFAULT 5.0")
            }
        }

        /** نسخه ۶: صندوق پیام */
        private val MIGRATION_5_6 = object : Migration(5, 6) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    "CREATE TABLE IF NOT EXISTS `app_message` (`id` INTEGER NOT NULL, `scope` TEXT NOT NULL, `title` TEXT NOT NULL, `body` TEXT NOT NULL, `createdAt` INTEGER NOT NULL, `repliesJson` TEXT NOT NULL, PRIMARY KEY(`id`))"
                )
            }
        }

        /** نسخه ۷: شمار تمدیدهای پنجرهٔ ورود و انقضای قطعی ۲۴ ساعته */
        private val MIGRATION_6_7 = object : Migration(6, 7) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE signal ADD COLUMN rearms INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE signal ADD COLUMN hardExpiresAt INTEGER NOT NULL DEFAULT 0")
            }
        }

        /** نسخه ۸: سود/زیان فارکس بر حسب پیپ */
        private val MIGRATION_7_8 = object : Migration(7, 8) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE signal ADD COLUMN resultPips REAL")
            }
        }

        /** نسخه ۹: زمان ورود به معامله (مستقل از زمان فعال شدن قدیمی) */
        private val MIGRATION_8_9 = object : Migration(8, 9) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE signal ADD COLUMN enteredAt INTEGER NOT NULL DEFAULT 0")
                db.execSQL("UPDATE signal SET enteredAt=activatedAt WHERE enteredAt=0 AND activatedAt>0")
            }
        }

        @Volatile
        private var INSTANCE: AppDatabase? = null

        fun getInstance(context: Context): AppDatabase {
            return INSTANCE ?: synchronized(this) {
                INSTANCE ?: Room.databaseBuilder(
                    context.applicationContext,
                    AppDatabase::class.java,
                    "bazarban_db"
                )
                    .addMigrations(MIGRATION_1_2, MIGRATION_2_3, MIGRATION_3_4, MIGRATION_4_5, MIGRATION_5_6, MIGRATION_6_7, MIGRATION_7_8, MIGRATION_8_9)
                    .fallbackToDestructiveMigration()
                    .build()
                    .also { INSTANCE = it }
            }
        }
    }
}