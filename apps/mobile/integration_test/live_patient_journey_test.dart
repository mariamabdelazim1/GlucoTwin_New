import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:glucotwin/patient_app.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

const email = String.fromEnvironment('UI_TEST_EMAIL',
    defaultValue: 'ios.accept.20261111@example.test');
const patientName = String.fromEnvironment('UI_TEST_NAME',
    defaultValue: 'iOS Acceptance Patient');
const password = 'SyntheticPass123!';

Finder field(String label) => find.byWidgetPredicate(
    (widget) => widget is TextField && widget.decoration?.labelText == label);

Future<void> waitFor(WidgetTester tester, Finder finder,
    {Duration timeout = const Duration(seconds: 20)}) async {
  final end = DateTime.now().add(timeout);
  while (finder.evaluate().isEmpty && DateTime.now().isBefore(end)) {
    await tester.pump(const Duration(milliseconds: 250));
  }
  expect(finder, findsWidgets, reason: 'Timed out waiting for $finder');
}

Future<void> tapVisible(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder.first);
  await tester.tap(finder.first);
  await tester.pumpAndSettle();
}

Future<void> bringIntoView(WidgetTester tester, Finder finder) async {
  for (var attempt = 0; attempt < 12; attempt++) {
    final rect = tester.getRect(finder.first);
    if (rect.top >= 100 && rect.bottom <= 740) return;
    await tester.drag(
        find.byType(ListView).first, Offset(0, rect.bottom > 740 ? -220 : 220));
    await tester.pumpAndSettle();
  }
  fail('Could not bring $finder into the tappable viewport.');
}

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('real iOS patient journey writes and reloads clinical records',
      (tester) async {
    await const FlutterSecureStorage(
      iOptions: IOSOptions(
          accessibility: KeychainAccessibility.first_unlock_this_device),
    ).deleteAll();
    await (await SharedPreferences.getInstance()).clear();
    await tester.pumpWidget(const PatientMobileApp());
    await waitFor(tester, find.text('New patient? Create account'));
    await tapVisible(tester, find.text('New patient? Create account'));
    await waitFor(tester, field('Full name'));

    await tester.enterText(field('Full name'), patientName);
    await tester.enterText(field('Age'), '31');
    await tester.enterText(field('Weight kg'), '68');
    await tester.enterText(field('Height cm'), '170');
    await tester.enterText(field('Email'), email);
    await tester.enterText(field('Password'), password);
    expect(find.text('Choose your doctor'), findsNothing);
    await tapVisible(tester, find.text('Create account'));

    await waitFor(tester, find.text('Hello, $patientName'));
    await tapVisible(tester, find.text('Care'));
    await waitFor(tester, find.text('No doctor selected'));
    await tapVisible(tester, find.text('Find a doctor'));
    await waitFor(tester, find.textContaining('Dr. Sarah'));
    await tapVisible(tester, find.textContaining('Dr. Sarah'));
    await tapVisible(tester, find.text('Send request'));
    await waitFor(tester, find.text('Request: pending'));
    expect(find.text('Messaging opens after your doctor accepts your request.'),
        findsOneWidget);

    await tapVisible(tester, find.text('Record'));
    await tapVisible(tester, find.text('Record reading'));
    await tester.enterText(field('Glucose mg/dL'), '143');
    await tapVisible(tester, find.text('Save'));
    await waitFor(tester, find.textContaining('143'));

    await tapVisible(tester, find.text('Log bolus'));
    expect(field('Pre-meal glucose mg/dL'), findsNothing);
    await tester.enterText(field('Carbs (g, optional)'), '-1');
    await tester.enterText(field('Bolus units'), '1');
    await tapVisible(tester, find.text('Save'));
    await waitFor(tester, find.textContaining('finite, non-negative'));
    await tester.enterText(field('Carbs (g, optional)'), '');
    await tester.enterText(field('Bolus units'), '4.5');
    await tapVisible(tester, find.text('Save'));
    await waitFor(tester, find.textContaining('4.5 U at'));
    expect(find.text('Carbs: Not provided'), findsWidgets);

    await tapVisible(tester, find.text('Add food'));
    await tester.enterText(field('Food items'), 'Synthetic planned meal');
    await tester.enterText(field('Carbs g'), '42');
    await tapVisible(tester, find.text('Save'));
    await waitFor(tester, find.textContaining('Synthetic planned meal'));
    expect(find.textContaining('42g carbs · planned'), findsOneWidget);

    await tapVisible(tester, find.text('Profile'));
    await bringIntoView(tester, find.text('Add contact'));
    await tester.tap(find.text('Add contact'));
    await tester.pumpAndSettle();
    await tester.enterText(field('Name'), 'Synthetic Contact One');
    await tester.enterText(field('Relationship'), 'Sibling');
    await tester.enterText(field('Phone with country code'), '+201000000001');
    await tapVisible(tester, find.text('Primary contact'));
    await tapVisible(tester, find.text('Save'));
    await waitFor(tester, find.textContaining('Synthetic Contact One'));

    final profileList = find.byType(ListView).last;
    await tester.drag(profileList, const Offset(0, -600));
    await tester.pumpAndSettle();
    await tester.drag(profileList, const Offset(0, -400));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(OutlinedButton, 'Sign out'));
    await tester.pumpAndSettle();
    await tapVisible(tester, find.text('Sign in'));
    await waitFor(tester, field('Email'));
    await tester.enterText(field('Email'), email);
    await tester.enterText(field('Password'), 'wrong-password');
    await tapVisible(tester, find.text('Sign in'));
    await waitFor(tester, find.textContaining('Incorrect'));
    await tester.enterText(field('Password'), password);
    await tapVisible(tester, find.text('Sign in'));
    await waitFor(tester, find.text('Hello, $patientName'));
    await tapVisible(tester, find.text('Record'));
    expect(find.textContaining('143'), findsWidgets);
    expect(find.textContaining('Synthetic planned meal'), findsOneWidget);
  });
}
