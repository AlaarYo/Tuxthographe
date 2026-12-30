package fr.tuxthographe.android

import fr.tuxthographe.android.core.ErrorCatalog
import fr.tuxthographe.android.core.TtftTimeoutException
import fr.tuxthographe.android.core.TuxCatalogError
import fr.tuxthographe.android.llm.LlmApiException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.UnknownHostException

class ErrorCatalogTest {
    @Test
    fun containsAll16StableErrorCodes() {
        assertEquals(16, ErrorCatalog.ERROR_CATALOG.size)
        for (code in ErrorCatalog.CODES) {
            val desc = ErrorCatalog.getDescriptor(code)
            assertEquals(code, desc.code)
            assertTrue(desc.title.isNotBlank())
            assertTrue(desc.message.isNotBlank())
            assertTrue(desc.actions.isNotEmpty())
        }
    }

    @Test
    fun classifiesCommonExceptionsAndStatuses() {
        assertEquals("TUX-API-401", ErrorCatalog.classifyException(LlmApiException("invalid", 401)).code)
        assertEquals("TUX-API-402", ErrorCatalog.classifyException(LlmApiException("credit balance too low", 400)).code)
        assertEquals("TUX-API-404", ErrorCatalog.classifyException(LlmApiException("not found", 404)).code)
        assertEquals("TUX-API-429", ErrorCatalog.classifyException(LlmApiException("quota", 429)).code)
        assertEquals("TUX-API-503", ErrorCatalog.classifyException(LlmApiException("overloaded", 529)).code)
        assertEquals("TUX-API-TIMEOUT", ErrorCatalog.classifyException(TtftTimeoutException("no bytes", 4000)).code)
        assertEquals("TUX-NET-DNS", ErrorCatalog.classifyException(UnknownHostException("bad.host")).code)
        assertEquals("TUX-PRIV-BLOCK", ErrorCatalog.classifyException(TuxCatalogError("TUX-PRIV-BLOCK")).code)
        assertEquals("TUX-UNKNOWN", ErrorCatalog.classifyException(IllegalStateException("mystery")).code)
    }
}
