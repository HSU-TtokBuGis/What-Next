package com.amp.whatnext.performer.event;

import com.amp.whatnext.notification.service.ExpoPushService;
import com.amp.whatnext.user.entity.Role;
import com.amp.whatnext.user.repository.UserRepository;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class HelpRequestCreatedListenerTest {
    private static final String TITLE = "새 도움 요청이 도착했어요";

    private final UserRepository userRepository = mock(UserRepository.class);
    private final ExpoPushService expoPushService = mock(ExpoPushService.class);
    private final HelpRequestCreatedListener listener = new HelpRequestCreatedListener(userRepository, expoPushService);

    @Test
    void 같은_조직의_전수자_모두에게_질문을_담아_알린다() {
        when(userRepository.findIdsByOrganizationIdAndRole(1L, Role.EXPERT)).thenReturn(List.of(10L, 11L));

        listener.notifyExperts(new HelpRequestCreatedEvent("q-1", "보증기간은 얼마나 돼요?", 1L));

        Map<String, String> data = Map.of("requestId", "q-1");
        verify(expoPushService).sendToUser(10L, TITLE, "보증기간은 얼마나 돼요?", data);
        verify(expoPushService).sendToUser(11L, TITLE, "보증기간은 얼마나 돼요?", data);
    }

    @Test
    void 조직에_전수자가_없으면_보내지_않는다() {
        when(userRepository.findIdsByOrganizationIdAndRole(2L, Role.EXPERT)).thenReturn(List.of());

        listener.notifyExperts(new HelpRequestCreatedEvent("q-1", "질문", 2L));

        verify(expoPushService, never()).sendToUser(anyLong(), anyString(), anyString(), any());
    }

    @Test
    void 긴_질문은_줄이고_질문이_없으면_기본_문구를_보낸다() {
        when(userRepository.findIdsByOrganizationIdAndRole(1L, Role.EXPERT)).thenReturn(List.of(10L));

        listener.notifyExperts(new HelpRequestCreatedEvent("q-long", "가".repeat(100), 1L));
        listener.notifyExperts(new HelpRequestCreatedEvent("q-empty", null, 1L));

        verify(expoPushService).sendToUser(10L, TITLE, "가".repeat(80) + "…", Map.of("requestId", "q-long"));
        verify(expoPushService).sendToUser(10L, TITLE, "받은 도움 요청에서 질문을 확인해 주세요.", Map.of("requestId", "q-empty"));
    }

    @Test
    void 알림_발송이_실패해도_예외를_밖으로_던지지_않는다() {
        when(userRepository.findIdsByOrganizationIdAndRole(1L, Role.EXPERT)).thenReturn(List.of(10L));
        doThrow(new IllegalStateException("push down"))
                .when(expoPushService).sendToUser(eq(10L), anyString(), anyString(), any());

        assertThatCode(() -> listener.notifyExperts(new HelpRequestCreatedEvent("q-1", "질문", 1L)))
                .doesNotThrowAnyException();
    }
}
